from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
from pathlib import Path, PurePosixPath
from typing import Any, Iterable

from .models import InputManifest


RACY_WINDOW_NS = 50_000_000


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_json(value: object) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return sha256_bytes(raw)


def _excluded(rel: str, excludes: tuple[str, ...]) -> bool:
    parts = Path(rel).parts
    return any(p in parts for p in excludes) or any(p.endswith(".egg-info") for p in parts) or rel.startswith(".engineering/") or rel.startswith("reports/")


def _collect_manifest_paths(
    root: Path,
    include_roots: Iterable[str] | None = None,
    excludes: tuple[str, ...] = (".git", ".venv", "venv", "__pycache__"),
) -> list[tuple[str, Path]]:
    root = root.resolve()
    roots = [root / x for x in include_roots] if include_roots else [root]
    excludes = tuple(set(excludes) | {".git", ".engineering", "reports", ".venv", "venv", "__pycache__"})
    collected: list[tuple[str, Path]] = []
    seen: set[str] = set()
    for base in roots:
        if not base.exists():
            continue
        if base.is_symlink():
            raise ValueError(f"纳管根不能是符号链接: {base}")
        if base.is_file():
            files = [base]
        else:
            descendants = sorted(base.rglob("*"))
            linked_dirs = [path for path in descendants if path.is_symlink() and path.is_dir()]
            if linked_dirs:
                raise ValueError(f"纳管树不能包含符号链接目录: {linked_dirs[0]}")
            files = [path for path in descendants if path.is_file()]
        for path in files:
            try:
                rel = path.resolve().relative_to(root).as_posix()
            except ValueError as exc:
                raise ValueError(f"纳管路径解析后逃出仓库根: {path}") from exc
            if rel in seen or _excluded(rel, excludes):
                continue
            seen.add(rel)
            collected.append((rel, path))
    collected.sort(key=lambda item: item[0])
    return collected


def build_manifest(root: Path, include_roots: Iterable[str] | None = None,
                   excludes: tuple[str, ...] = (".git", ".venv", "venv", "__pycache__")) -> InputManifest:
    entries: list[tuple[str, str]] = []
    for rel, path in _collect_manifest_paths(root, include_roots, excludes):
        entries.append((rel, sha256_bytes(path.read_bytes())))
    entries.sort()
    return InputManifest(tuple(entries), sha256_json([{"path": p, "sha256": h} for p, h in entries]))


def build_merkle_tree(entries: Iterable[tuple[str, str]]) -> dict[str, Any]:
    """Build a deterministic directory Merkle tree over sorted (path, sha256) pairs."""
    dir_children: dict[str, list[dict[str, str]]] = {"": []}
    for rel, digest in sorted(entries, key=lambda item: item[0]):
        posix = PurePosixPath(rel)
        parent = "" if len(posix.parts) == 1 else posix.parent.as_posix()
        dir_children.setdefault(parent, []).append({"kind": "blob", "name": posix.name, "sha256": digest})
        cur = posix.parent
        while str(cur) not in {".", ""}:
            d_str = cur.as_posix()
            dir_children.setdefault(d_str, [])
            p_str = "" if len(cur.parts) == 1 else cur.parent.as_posix()
            dir_children.setdefault(p_str, [])
            cur = cur.parent

    ordered_dirs = sorted(dir_children, key=lambda d: (-(d.count("/") + 1) if d else 0, -len(d), d))
    dir_digests: dict[str, str] = {}
    dir_entries: dict[str, list[dict[str, str]]] = {}
    child_tree_links: dict[str, dict[str, str]] = {}
    for d in ordered_dirs:
        if d:
            p = PurePosixPath(d)
            parent = "" if len(p.parts) == 1 else p.parent.as_posix()
            child_tree_links.setdefault(parent, {})[p.name] = d
        children = list(dir_children[d])
        for cname, cpath in child_tree_links.get(d, {}).items():
            children.append({"kind": "tree", "name": cname, "sha256": dir_digests[cpath]})
        children.sort(key=lambda item: (item["name"], item["kind"]))
        dir_entries[d] = children
        dir_digests[d] = sha256_json(children)

    return {
        "root": dir_digests.get("", sha256_json([])),
        "directories": {d: {"digest": dir_digests[d], "entries": dir_entries[d]} for d in sorted(dir_digests)},
    }


def merkle_proof(entries: Iterable[tuple[str, str]], target_path: str) -> list[dict[str, Any]]:
    """Produce an O(depth) sibling inclusion proof from target_path to the Merkle root."""
    tree = build_merkle_tree(entries)
    posix = PurePosixPath(target_path)
    parent = "" if len(posix.parts) == 1 else posix.parent.as_posix()
    if parent not in tree["directories"]:
        raise KeyError(f"Path not in Merkle tree: {target_path}")
    if not any(e["kind"] == "blob" and e["name"] == posix.name for e in tree["directories"][parent]["entries"]):
        raise KeyError(f"Path not in Merkle tree: {target_path}")

    proof: list[dict[str, Any]] = []
    cur_dir = parent
    cur_name = posix.name
    cur_kind = "blob"
    while True:
        siblings = [
            e for e in tree["directories"][cur_dir]["entries"]
            if not (e["name"] == cur_name and e["kind"] == cur_kind)
        ]
        proof.append({
            "directory": cur_dir,
            "child_name": cur_name,
            "child_kind": cur_kind,
            "siblings": siblings,
        })
        if cur_dir == "":
            break
        cur_p = PurePosixPath(cur_dir)
        cur_name = cur_p.name
        cur_kind = "tree"
        cur_dir = "" if len(cur_p.parts) == 1 else cur_p.parent.as_posix()
    return proof


def verify_merkle_proof(merkle_root: str, target_path: str, file_sha256: str, proof: list[dict[str, Any]]) -> bool:
    """Verify an inclusion proof against a Merkle root without reading other files."""
    if not proof:
        return False
    posix = PurePosixPath(target_path)
    cur_hash = file_sha256
    cur_name = posix.name
    cur_kind = "blob"
    for idx, step in enumerate(proof):
        if step.get("child_name") != cur_name or step.get("child_kind") != cur_kind:
            return False
        combined = list(step.get("siblings", [])) + [{"kind": cur_kind, "name": cur_name, "sha256": cur_hash}]
        combined.sort(key=lambda item: (item["name"], item["kind"]))
        cur_hash = sha256_json(combined)
        cur_dir = step.get("directory")
        if cur_dir == "":
            return idx == len(proof) - 1 and cur_hash == merkle_root
        if not isinstance(cur_dir, str):
            return False
        d_posix = PurePosixPath(cur_dir)
        cur_name = d_posix.name
        cur_kind = "tree"
    return False


def _write_stat_cache(cache_path: Path, payload: dict[str, Any]) -> None:
    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=f".{cache_path.name}.", suffix=".tmp", dir=cache_path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            os.replace(tmp, cache_path)
        finally:
            try:
                os.unlink(tmp)
            except FileNotFoundError:
                pass
    except OSError:
        pass


def seed_manifest_cache(
    root: Path,
    manifest: InputManifest,
    cache_path: Path,
) -> None:
    """Persist stat metadata for an already-hashed manifest using the racy-clean window."""
    root = root.resolve()
    now_ns = time.time_ns()
    files_meta: dict[str, list[Any]] = {}
    for rel, digest in manifest.entries:
        try:
            st = (root / rel).stat()
            files_meta[rel] = [st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns, digest]
        except OSError:
            continue
    merkle_root = build_merkle_tree(manifest.entries)["root"]
    _write_stat_cache(cache_path, {
        "schema_version": 1,
        "saved_ns": now_ns,
        "merkle_root": merkle_root,
        "files": files_meta,
    })


def build_manifest_cached(
    root: Path,
    include_roots: Iterable[str] | None = None,
    excludes: tuple[str, ...] = (".git", ".venv", "venv", "__pycache__"),
    cache_path: Path | None = None,
) -> InputManifest:
    """Build InputManifest reusing SHA-256 for racy-safe unchanged stat entries."""
    collected = _collect_manifest_paths(root, include_roots, excludes)
    cached_files: dict[str, list[Any]] = {}
    saved_ns = 0
    if cache_path is not None and cache_path.exists() and not cache_path.is_symlink():
        try:
            raw = json.loads(cache_path.read_text(encoding="utf-8"))
            if (isinstance(raw, dict) and raw.get("schema_version") == 1
                    and isinstance(raw.get("saved_ns"), int)
                    and isinstance(raw.get("files"), dict)):
                saved_ns = raw["saved_ns"]
                cached_files = raw["files"]
        except (OSError, ValueError, TypeError):
            cached_files = {}
            saved_ns = 0

    now_ns = time.time_ns()
    entries: list[tuple[str, str]] = []
    new_files: dict[str, list[Any]] = {}
    for rel, path in collected:
        st = path.stat()
        stat_tuple = [st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns]
        cached = cached_files.get(rel)
        if (isinstance(cached, list) and len(cached) == 5
                and cached[:4] == stat_tuple
                and isinstance(cached[4], str)
                and st.st_mtime_ns < saved_ns - RACY_WINDOW_NS):
            digest = cached[4]
        else:
            digest = sha256_bytes(path.read_bytes())
        entries.append((rel, digest))
        new_files[rel] = [*stat_tuple, digest]

    entries.sort()
    manifest = InputManifest(tuple(entries), sha256_json([{"path": p, "sha256": h} for p, h in entries]))
    if cache_path is not None:
        merkle_root = build_merkle_tree(entries)["root"]
        _write_stat_cache(cache_path, {
            "schema_version": 1,
            "saved_ns": now_ns,
            "merkle_root": merkle_root,
            "files": new_files,
        })
    return manifest
