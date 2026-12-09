from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import yaml

from epe.adapters.repository import load_config
from epe.core.fingerprint import (
    build_manifest,
    build_manifest_cached,
    build_merkle_tree,
    merkle_proof,
    verify_merkle_proof,
)
from epe.core.models import Task
from epe.governance.risk import derive_risk_floor, effective_protected_paths
from epe.graph.builder import build_graph, build_graph_incremental, gc_generations, load_graph
from epe.parsers.python import parse_python_tree
from epe.verification.runner import assess_defeasible_validity, run_checks


SOURCE = Path(__file__).resolve().parents[2] / "src"


def _run_cli(root: Path, *args: str):
    env = dict(os.environ, PYTHONPATH=str(SOURCE))
    proc = subprocess.run(
        [sys.executable, "-m", "epe", "--root", str(root), "--format", "json", *args],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
    )
    assert proc.stderr == "", proc.stderr
    return proc.returncode, json.loads(proc.stdout)


def _setup_two_module_repo(root: Path, *, enforce_risk_floor: bool = True) -> dict:
    code, res = _run_cli(root, "init")
    assert code == 0 and res["status"] == "passed"
    (root / "docs/modules").mkdir(parents=True, exist_ok=True)
    (root / "docs/classes").mkdir(parents=True, exist_ok=True)
    (root / "engineering/contracts").mkdir(parents=True, exist_ok=True)
    (root / "src/pkg/core").mkdir(parents=True, exist_ok=True)
    (root / "src/pkg/leaf").mkdir(parents=True, exist_ok=True)
    (root / "tests").mkdir(parents=True, exist_ok=True)

    (root / "docs/modules/core.md").write_text(
        "---\nid: MOD-CORE\ntype: Module\nname: Core\ndesign_status: approved\n---\n",
        encoding="utf-8",
    )
    (root / "docs/modules/leaf.md").write_text(
        "---\nid: MOD-LEAF\ntype: Module\nname: Leaf\ndesign_status: approved\n---\n",
        encoding="utf-8",
    )
    (root / "docs/classes/core.md").write_text(
        "---\nid: CLASS-CORE-001\ntype: Class\nname: CoreSvc\ndesign_status: approved\n"
        "implementation_status: implemented\n"
        "implementation:\n  - path: src/pkg/core/svc.py\n    symbol: CoreSvc\n"
        "verification:\n  - test_id: TEST-CORE-001\n    path: tests/test_core.py\n---\n# CoreSvc\n",
        encoding="utf-8",
    )
    (root / "engineering/contracts/CONTRACT-001.yaml").write_text(
        yaml.safe_dump({
            "schema_version": 1, "id": "CONTRACT-001", "type": "Contract", "name": "Core API",
            "version": 1, "schema": {"type": "object"},
        }, sort_keys=False),
        encoding="utf-8",
    )
    (root / "src/pkg/__init__.py").write_text("", encoding="utf-8")
    (root / "src/pkg/core/__init__.py").write_text("", encoding="utf-8")
    (root / "src/pkg/core/util.py").write_text("def inc(x: int) -> int:\n    return x + 1\n", encoding="utf-8")
    (root / "src/pkg/core/svc.py").write_text(
        "from pkg.core.util import inc\n\nclass CoreSvc:\n    def run(self, x: int) -> int:\n        return inc(x)\n",
        encoding="utf-8",
    )
    (root / "src/pkg/leaf/__init__.py").write_text("", encoding="utf-8")
    (root / "src/pkg/leaf/adapter.py").write_text(
        "from pkg.core.svc import CoreSvc\n\ndef handle(x: int) -> int:\n    return CoreSvc().run(x)\n",
        encoding="utf-8",
    )
    (root / "tests/test_core.py").write_text(
        "from pkg.core.svc import CoreSvc\n\ndef test_run():\n    assert CoreSvc().run(1) == 2\n",
        encoding="utf-8",
    )

    cfg_path = root / "engineering/epe.yaml"
    cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    cfg["managed"]["contract_roots"] = ["engineering/contracts"]
    cfg["managed"]["module_roots"] = {
        "MOD-CORE": ["src/pkg/core", "src/pkg/__init__.py"],
        "MOD-LEAF": ["src/pkg/leaf"],
    }
    cfg["governance_policy"] = {
        "enforce_risk_floor": enforce_risk_floor,
        "protected_paths": ["engineering/epe.yaml", "engineering/policies/**"],
        "high_risk_paths": ["engineering/epe.yaml", "engineering/policies/**", "engineering/contracts/**"],
        "medium_blast_threshold": 2,
        "high_blast_threshold": 50,
    }
    cfg_path.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")
    (root / "engineering/policies/verification.yaml").write_text(
        yaml.safe_dump({
            "schema_version": 1,
            "checks": [{
                "id": "unit", "kind": "test", "result_parser": "pytest", "version": "1",
                "command": [sys.executable, "-m", "pytest", "-q", "tests"],
                "max_age_seconds": 3600,
            }],
        }, sort_keys=False),
        encoding="utf-8",
    )
    return cfg


def test_risk_floor_and_effective_protected_paths_block_downgrade(tmp_path):
    cfg = _setup_two_module_repo(tmp_path, enforce_risk_floor=True)
    # Direct unit checks on derive_risk_floor and effective_protected_paths
    task_contract = Task("TASK-1", "feature", "Edit contract", ["ok"], "low", ["CONTRACT-001"], "CHANGE-1", "active")
    info_c = derive_risk_floor(task_contract, None, cfg)
    assert info_c["floor_risk"] == "high" and info_c["downgraded"] is True and info_c["effective_risk"] == "high"

    task_mod = Task("TASK-2", "feature", "Edit module", ["ok"], "low", ["MOD-CORE"], "CHANGE-2", "active")
    info_m = derive_risk_floor(task_mod, None, cfg)
    assert info_m["floor_risk"] == "medium" and info_m["downgraded"] is True and info_m["effective_risk"] == "medium"

    info_blast = derive_risk_floor(
        Task("TASK-3", "feature", "Edit core", ["ok"], "low", ["CLASS-CORE-001"], "CHANGE-3", "active"),
        None, cfg, determined_blast_radius=55,
    )
    assert info_blast["floor_risk"] == "high" and "blast_radius>=50" in info_blast["reasons"]

    info_path = derive_risk_floor(
        Task("TASK-4", "feature", "Edit policy", ["ok"], "low", ["CLASS-CORE-001"], "CHANGE-4", "active"),
        None, cfg, modified_paths=["engineering/policies/extra.yaml"],
    )
    assert info_path["floor_risk"] == "high" and "high_risk_path_modified" in info_path["reasons"]

    merged_prot = effective_protected_paths({"protected": []}, cfg)
    assert "engineering/epe.yaml" in merged_prot and "engineering/policies/**" in merged_prot

    # CLI check blocks low-risk task targeting CONTRACT-001 and blocks wide-scope edit to config-protected path
    (tmp_path / "task.yaml").write_text(yaml.safe_dump({
        "schema_version": 1, "id": "TASK-DOWNGRADE", "type": "feature",
        "objective": "Downgraded contract edit", "acceptance": ["passes"],
        "risk": "low", "target_entities": ["CONTRACT-001"], "changeset": "CHANGE-DOWNGRADE",
    }, sort_keys=False), encoding="utf-8")
    (tmp_path / "change.yaml").write_text(yaml.safe_dump({
        "schema_version": 1, "id": "CHANGE-DOWNGRADE", "task": "TASK-DOWNGRADE", "owner": "dev",
        "affected_entities": ["CONTRACT-001"], "write_scope": ["**"], "protected": [],
        "dependencies": [], "status": "planned",
    }, sort_keys=False), encoding="utf-8")
    assert _run_cli(tmp_path, "task", "create", "--file", "task.yaml")[0] == 0
    assert _run_cli(tmp_path, "task", "transition", "TASK-DOWNGRADE", "activate")[0] == 0
    assert _run_cli(tmp_path, "changeset", "create", "--file", "change.yaml")[0] == 0
    assert _run_cli(tmp_path, "changeset", "transition", "CHANGE-DOWNGRADE", "activate")[0] == 0
    assert _run_cli(tmp_path, "graph", "build")[0] == 0
    # Mutate a config-protected policy path even though changeset.protected == []
    (tmp_path / "engineering/policies/extra.yaml").write_text("dummy: 1\n", encoding="utf-8")
    code, checked = _run_cli(tmp_path, "check", "--task", "TASK-DOWNGRADE")
    assert code == 1 and checked["status"] == "blocked"
    codes = {d["code"] for d in checked["diagnostics"]}
    assert "EPE-RISK-DOWNGRADE" in codes
    assert "EPE-GATE-APPROVAL" in codes
    assert "EPE-GATE-SCOPE" in codes
    assert checked["data"]["risk_assessment"]["effective_risk"] == "high"


def test_merkle_proofs_racy_safe_manifest_cache_and_gc(tmp_path):
    _setup_two_module_repo(tmp_path)
    cfg, _ = load_config(tmp_path)
    assert cfg is not None

    # Wait > 50 ms so files sit cleanly outside the racy window
    time.sleep(0.065)
    cache_path = tmp_path / ".engineering/manifest_stat_cache.json"
    cold = build_manifest(tmp_path, ["src", "docs", "tests", "engineering/contracts", "engineering/epe.yaml"])
    cached_1 = build_manifest_cached(
        tmp_path, ["src", "docs", "tests", "engineering/contracts", "engineering/epe.yaml"],
        cache_path=cache_path,
    )
    assert cached_1 == cold and cache_path.exists()

    # Wait past racy window and verify stat-cache hit still equals cold build_manifest
    time.sleep(0.065)
    cached_2 = build_manifest_cached(
        tmp_path, ["src", "docs", "tests", "engineering/contracts", "engineering/epe.yaml"],
        cache_path=cache_path,
    )
    assert cached_2 == cold

    # Sub-50ms equal-size rewrite MUST NOT hit stale stat cache (racy-clean safety)
    target = tmp_path / "src/pkg/core/util.py"
    target.write_text("def inc(x: int) -> int:\n    return x + 2\n", encoding="utf-8")
    expected_after = build_manifest(tmp_path, ["src", "docs", "tests", "engineering/contracts", "engineering/epe.yaml"])
    cached_after = build_manifest_cached(
        tmp_path, ["src", "docs", "tests", "engineering/contracts", "engineering/epe.yaml"],
        cache_path=cache_path,
    )
    assert cached_after == expected_after and cached_after.digest != cold.digest

    # Directory Merkle tree + inclusion proof verification
    tree = build_merkle_tree(cached_after.entries)
    digest_map = dict(cached_after.entries)
    proof = merkle_proof(cached_after.entries, "src/pkg/core/util.py")
    assert verify_merkle_proof(tree["root"], "src/pkg/core/util.py", digest_map["src/pkg/core/util.py"], proof)
    assert not verify_merkle_proof(tree["root"], "src/pkg/core/util.py", "0" * 64, proof)

    # Incremental graph build equivalence + generation GC
    from epe.cli import _load_registry
    reg = _load_registry(tmp_path, cfg).registry
    snap = None
    for idx in range(4):
        target.write_text(f"def inc(x: int) -> int:\n    return x + {idx + 3}\n", encoding="utf-8")
        if snap is None:
            c, _ = parse_python_tree(tmp_path, cfg["managed"]["code_roots"])
            res = build_graph(tmp_path, reg, c, cfg)
        else:
            res = build_graph_incremental(tmp_path, reg, snap, cfg)
        assert res.published and res.snapshot is not None
        snap = res.snapshot
    gc_res = gc_generations(tmp_path, cfg, keep=2)
    assert len(gc_res["kept"]) == 2 and gc_res["active"] in gc_res["kept"] and len(gc_res["removed"]) == 2
    loaded, gds = load_graph(tmp_path, cfg)
    assert loaded is not None and not gds


def test_atms_assumption_slice_undercut_vs_rebutted_and_blind_spot(tmp_path):
    cfg = _setup_two_module_repo(tmp_path)
    assert _run_cli(tmp_path, "graph", "build")[0] == 0
    snap, _ = load_graph(tmp_path, cfg)
    assert snap is not None

    old_pypath = os.environ.get("PYTHONPATH")
    os.environ["PYTHONPATH"] = str(tmp_path / "src")
    try:
        evidences, ds = run_checks(tmp_path, cfg, "TASK-SLICE", "CHANGE-SLICE")
        assert not ds and len(evidences) == 1
    finally:
        if old_pypath is None:
            os.environ.pop("PYTHONPATH", None)
        else:
            os.environ["PYTHONPATH"] = old_pypath

    ev = evidences[0]
    req = yaml.safe_load((tmp_path / "engineering/policies/verification.yaml").read_text(encoding="utf-8"))["checks"][0]

    # 1. Clean state -> valid
    d_valid = assess_defeasible_validity(
        tmp_path, cfg, ev, req, snapshot=snap, target_entities=["CLASS-CORE-001"],
        extra_paths=["tests/test_core.py"],
    )
    assert d_valid["status"] == "valid" and d_valid["slice_status"] == "valid" and d_valid["slice_complete"]

    # 2. Disjoint leaf edit (src/pkg/leaf/adapter.py) -> workspace undercut, ATMS slice still valid!
    leaf = tmp_path / "src/pkg/leaf/adapter.py"
    orig_leaf = leaf.read_text(encoding="utf-8")
    leaf.write_text(orig_leaf + "\n# unrelated leaf comment\n", encoding="utf-8")
    d_leaf = assess_defeasible_validity(
        tmp_path, cfg, ev, req, snapshot=snap, target_entities=["CLASS-CORE-001"],
        extra_paths=["tests/test_core.py"],
    )
    assert d_leaf["status"] == "undercut"
    assert d_leaf["slice_status"] == "valid"
    assert d_leaf["defeated_assumptions"] == []

    # The CLI overwrites evidence["validity"] with the coarse result before
    # calling; that must not defeat the slice for a change outside it.
    d_cli_state = assess_defeasible_validity(
        tmp_path, cfg, dict(ev, validity="stale"), req, snapshot=snap,
        target_entities=["CLASS-CORE-001"], extra_paths=["tests/test_core.py"],
        prior_validity="valid",
    )
    assert d_cli_state["status"] == "undercut"
    assert d_cli_state["slice_status"] == "valid"
    assert d_cli_state["defeated_assumptions"] == []
    leaf.write_text(orig_leaf, encoding="utf-8")

    # 3. Upstream dependency edit (src/pkg/core/util.py) -> both workspace and ATMS slice undercut!
    util = tmp_path / "src/pkg/core/util.py"
    orig_util = util.read_text(encoding="utf-8")
    util.write_text("def inc(x: int) -> int:\n    return x + 10\n", encoding="utf-8")
    d_up = assess_defeasible_validity(
        tmp_path, cfg, ev, req, snapshot=snap, target_entities=["CLASS-CORE-001"],
        extra_paths=["tests/test_core.py"],
    )
    assert d_up["status"] == "undercut" and d_up["slice_status"] == "undercut"
    assert "src/pkg/core/util.py" in d_up["defeated_assumptions"]
    util.write_text(orig_util, encoding="utf-8")

    # 4. Failing assertion with unchanged inputs -> rebutted (not undercut)
    ev_fail = dict(ev, result="failed")
    d_reb = assess_defeasible_validity(
        tmp_path, cfg, ev_fail, req, snapshot=snap, target_entities=["CLASS-CORE-001"],
        extra_paths=["tests/test_core.py"],
    )
    assert d_reb["status"] == "rebutted" and d_reb["slice_status"] == "rebutted"
    assert d_reb["defeater_kind"] == "execution_rebuttal"

    # 4b. Aged-out record with unchanged inputs -> temporal undercut
    class _FutureClock:
        def now_utc(self) -> str:
            return "2099-01-01T00:00:00Z"

        def monotonic(self) -> float:
            return 0.0

    d_age = assess_defeasible_validity(
        tmp_path, cfg, ev, {**req, "max_age_seconds": 60}, snapshot=snap,
        target_entities=["CLASS-CORE-001"], extra_paths=["tests/test_core.py"],
        clock=_FutureClock(), prior_validity=ev.get("validity"),
    )
    assert d_age["status"] == "undercut"
    assert d_age["slice_status"] == "undercut"
    assert d_age["defeater_kind"] == "temporal_undercut"

    # 4c. Record already stale at creation -> cannot attest the slice
    d_stale = assess_defeasible_validity(
        tmp_path, cfg, dict(ev, validity="stale"), req, snapshot=snap,
        target_entities=["CLASS-CORE-001"], extra_paths=["tests/test_core.py"],
        prior_validity="stale",
    )
    assert d_stale["status"] == "undercut" and d_stale["slice_status"] == "undercut"
    assert d_stale["defeater_kind"] == "assumption_undercut"

    # 4d. Verification policy edit -> policy undercut
    policy_path = tmp_path / "engineering/policies/verification.yaml"
    original_policy = policy_path.read_text(encoding="utf-8")
    policy_path.write_text(original_policy + "# policy change\n", encoding="utf-8")
    d_pol = assess_defeasible_validity(
        tmp_path, cfg, ev, req, snapshot=snap,
        target_entities=["CLASS-CORE-001"], extra_paths=["tests/test_core.py"],
        prior_validity=ev.get("validity"),
    )
    assert d_pol["status"] == "undercut" and d_pol["defeater_kind"] == "policy_undercut"
    policy_path.write_text(original_policy, encoding="utf-8")

    # 5. Dynamic import blind spot -> slice_complete=False fails closed to full manifest
    leaf.write_text("import importlib\nimportlib.import_module('json')\n", encoding="utf-8")
    assert _run_cli(tmp_path, "graph", "build")[0] == 0
    snap_dyn, _ = load_graph(tmp_path, cfg)
    d_dyn = assess_defeasible_validity(
        tmp_path, cfg, ev, req, snapshot=snap_dyn, target_entities=["CLASS-CORE-001"],
        extra_paths=["tests/test_core.py"],
    )
    assert d_dyn["slice_complete"] is False and d_dyn["slice_status"] == "undercut"
