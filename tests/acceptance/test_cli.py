import json
from pathlib import Path

import yaml

from epe import __version__
from epe.cli import main


def test_init_is_idempotent_and_json(tmp_path, capsys):
    assert main(["--root", str(tmp_path), "--format", "json", "init"]) == 0
    first = json.loads(capsys.readouterr().out)
    assert first["status"] == "passed"
    assert "AGENTS.md" in first["data"]["created"]
    assert first["data"]["skipped"] == []
    charter = tmp_path / "AGENTS.md"
    assert charter.read_text(encoding="utf-8").startswith("# <PROJECT> Agent Charter")
    assert "initial scaffold" in charter.read_text(encoding="utf-8")
    assert main(["--root", str(tmp_path), "--format", "json", "init"]) == 0
    second = json.loads(capsys.readouterr().out)
    assert second["status"] == "passed"
    assert second["data"]["created"] == []
    assert second["data"]["skipped"] == ["AGENTS.md"]
    assert (tmp_path / "engineering/epe.yaml").exists()


def test_init_skips_existing_agents_charter_without_modifying_it(tmp_path, capsys):
    charter = tmp_path / "AGENTS.md"
    charter.write_text("# Custom rules\n", encoding="utf-8")
    before = charter.read_bytes()
    assert main(["--root", str(tmp_path), "--format", "json", "init"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "passed"
    assert result["data"]["created"] and "AGENTS.md" not in result["data"]["created"]
    assert result["data"]["skipped"] == ["AGENTS.md"]
    assert charter.read_bytes() == before
    assert (tmp_path / "engineering/epe.yaml").exists()


def test_init_derives_project_id_and_writes_safe_templates(tmp_path, capsys):
    root = tmp_path / "AIOps"
    assert main(["--root", str(root), "--format", "json", "init"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "passed"
    assert result["data"]["project_id"] == "PROJ-AIOPS"
    assert ".gitignore" in result["data"]["created"]
    assert (root / ".gitignore").read_text(encoding="utf-8") == ".engineering/\n"
    assert (root / "engineering/contracts").is_dir()
    config = yaml.safe_load((root / "engineering/epe.yaml").read_text(encoding="utf-8"))
    assert config["project_id"] == "PROJ-AIOPS"
    approval = yaml.safe_load((root / "engineering/templates/approval.yaml").read_text(encoding="utf-8"))
    assert approval["decision"] == "pending"
    assert approval["identity"]["id"] == ""
    assert approval["signature"] == ""
    assert approval["risk_scope"] == []
    assert "design_status: draft" in (root / "engineering/templates/adr.md").read_text(encoding="utf-8")
    for name in ("approval.yaml", "adr.md"):
        assert (root / "engineering/templates" / name).read_text(encoding="utf-8") == (
            Path("engineering/templates") / name
        ).read_text(encoding="utf-8")


def test_init_project_id_option_and_existing_id_preserved(tmp_path, capsys):
    root = tmp_path / "AIOps"
    assert main(["--root", str(root), "--format", "json", "init", "--project-id", "PROJ-CUSTOM"]) == 0
    capsys.readouterr()
    config = yaml.safe_load((root / "engineering/epe.yaml").read_text(encoding="utf-8"))
    assert config["project_id"] == "PROJ-CUSTOM"

    assert main(["--root", str(root), "--format", "json", "init"]) == 0
    second = json.loads(capsys.readouterr().out)
    assert second["status"] == "passed"
    assert second["data"]["created"] == []
    assert second["data"]["project_id"] == "PROJ-CUSTOM"


def test_init_rejects_invalid_project_id_before_writing(tmp_path, capsys):
    root = tmp_path / "AIOps"
    assert main(["--root", str(root), "--format", "json", "init", "--project-id", "not-valid"]) == 2
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "error"
    assert result["diagnostics"][0]["code"] == "EPE-INIT-PROJECT-ID"
    assert not root.exists()


def test_init_warns_about_existing_gitignore_without_rewriting_it(tmp_path, capsys):
    root = tmp_path / "existing-ignore"
    root.mkdir()
    gitignore = root / ".gitignore"
    gitignore.write_text("node_modules/\n", encoding="utf-8")
    before = gitignore.read_bytes()

    assert main(["--root", str(root), "--format", "json", "init"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "passed"
    assert gitignore.read_bytes() == before
    assert any(item["code"] == "EPE-INIT-GITIGNORE" and item["severity"] == "warning" for item in result["diagnostics"])

    gitignore.write_text("node_modules/\n.engineering/\n", encoding="utf-8")
    assert main(["--root", str(root), "--format", "json", "init"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert not any(item["code"] == "EPE-INIT-GITIGNORE" for item in result["diagnostics"])


def test_version_flag(capsys):
    assert main(["--version"]) == 0
    assert capsys.readouterr().out.strip() == f"epe {__version__}"


def test_init_rejects_symlinked_agents_charter_without_writing(tmp_path, capsys):
    outside = tmp_path.parent / f"{tmp_path.name}-outside-agents"; outside.write_text("keep", encoding="utf-8")
    (tmp_path / "AGENTS.md").symlink_to(outside)
    assert main(["--root", str(tmp_path), "--format", "json", "init"]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "blocked"
    assert any(item["code"] == "EPE-PATH-SYMLINK" and item["path"] == "AGENTS.md" for item in result["diagnostics"])
    assert not (tmp_path / "engineering/epe.yaml").exists()
    assert outside.read_text(encoding="utf-8") == "keep"


def test_init_rejects_directory_at_agents_charter_path(tmp_path, capsys):
    (tmp_path / "AGENTS.md").mkdir()
    assert main(["--root", str(tmp_path), "--format", "json", "init"]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "blocked"
    assert any(item["code"] == "EPE-INIT-CONFLICT" and item["path"] == "AGENTS.md" for item in result["diagnostics"])
    assert not (tmp_path / "engineering/epe.yaml").exists()


def test_unsupported_is_explicit(tmp_path, capsys):
    assert main(["--root", str(tmp_path), "--format", "json", "init"]) == 0
    capsys.readouterr()
    assert main(["--root", str(tmp_path), "--format", "json", "design", "create", "CLASS-001"]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["status"] == "passed"


def test_existing_file_conflict_does_not_overwrite(tmp_path, capsys):
    path = tmp_path / "engineering/epe.yaml"
    path.parent.mkdir(parents=True)
    path.write_text("project_id: custom\n", encoding="utf-8")
    before = path.read_bytes()
    assert main(["--root", str(tmp_path), "--format", "json", "init"]) == 1
    output = json.loads(capsys.readouterr().out)
    assert output["status"] == "blocked"
    assert path.read_bytes() == before
    assert not (tmp_path / "AGENTS.md").exists()


def test_init_rejects_target_and_parent_symlinks_without_writing(tmp_path, capsys):
    outside = tmp_path.parent / f"{tmp_path.name}-outside"; outside.mkdir()
    (tmp_path / "engineering").symlink_to(outside, target_is_directory=True)
    assert main(["--root", str(tmp_path), "--format", "json", "init"]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["diagnostics"][0]["code"] == "EPE-PATH-SYMLINK"
    assert not (outside / "epe.yaml").exists()


def test_init_rejects_symlinked_target_file(tmp_path, capsys):
    outside = tmp_path.parent / f"{tmp_path.name}-outside-file"; outside.write_text("keep")
    (tmp_path / "engineering").mkdir()
    (tmp_path / "engineering/epe.yaml").symlink_to(outside)
    assert main(["--root", str(tmp_path), "--format", "json", "init"]) == 1
    result = json.loads(capsys.readouterr().out)
    assert any(item["code"] == "EPE-PATH-SYMLINK" for item in result["diagnostics"])
    assert outside.read_text() == "keep"


def test_init_rolls_back_files_created_before_storage_failure(tmp_path, capsys, monkeypatch):
    from pathlib import Path

    original_open = Path.open

    def fail_bugfix(path, *args, **kwargs):
        mode = args[0] if args else kwargs.get("mode", "r")
        if path.name == "bugfix.yaml" and mode == "x":
            raise OSError("injected init storage failure")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", fail_bugfix)
    assert main(["--root", str(tmp_path), "--format", "json", "init"]) == 3
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "error"
    assert not (tmp_path / "engineering/epe.yaml").exists()
    assert not (tmp_path / "engineering/policies/architecture.yaml").exists()
    assert not (tmp_path / "AGENTS.md").exists()
    assert not list((tmp_path / ".engineering").glob(".write.lock")) if (tmp_path / ".engineering").exists() else True


def test_init_rejects_symlinked_derived_directory(tmp_path, capsys):
    outside = tmp_path.parent / f"{tmp_path.name}-derived-outside"
    outside.mkdir()
    (tmp_path / ".engineering").symlink_to(outside, target_is_directory=True)
    assert main(["--root", str(tmp_path), "--format", "json", "init"]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["diagnostics"][0]["code"] == "EPE-PATH-SYMLINK"
    assert result["data"] == {"created": [], "skipped": []}
    assert not (outside / ".write.lock").exists()


def test_cli_safe_input_rejects_symlinked_parent_for_task_file(tmp_path, capsys):
    outside = tmp_path.parent / f"{tmp_path.name}-task-outside"; outside.mkdir()
    (tmp_path / "linked").symlink_to(outside, target_is_directory=True)
    task = tmp_path / "task.yaml"
    task.write_text("id: TASK-001\ntype: feature\nobjective: x\nacceptance: [ok]\nrisk: low\ntarget_entities: [CLASS-001]\n", encoding="utf-8")
    assert main(["--root", str(tmp_path), "--format", "json", "init"]) == 0; capsys.readouterr()
    assert main(["--root", str(tmp_path), "--format", "json", "task", "create", "--file", "linked/task.yaml"]) == 2
    result = json.loads(capsys.readouterr().out)
    assert result["diagnostics"][0]["code"] == "EPE-PATH-OUTSIDE"
    assert not (outside / "task.yaml").exists()


def test_parameter_and_path_errors_use_exit_code_two(tmp_path, capsys):
    outside = tmp_path.parent / f"{tmp_path.name}-outside-exit"; outside.mkdir()
    (tmp_path / "engineering").symlink_to(outside, target_is_directory=True)
    assert main(["--root", str(tmp_path), "--format", "json", "init"]) == 1
    # init reports a domain blocking result, while direct configuration errors map to 2.
    capsys.readouterr()
    valid = tmp_path / "valid"; valid.mkdir()
    assert main(["--root", str(valid), "--format", "json", "init"]) == 0
    capsys.readouterr()
    assert main(["--root", str(valid), "--format", "json", "task", "classify", "BAD-ID"]) == 2
    result = json.loads(capsys.readouterr().out)
    assert result["diagnostics"][0]["code"] == "EPE-TASK-ID"


def test_policy_and_task_schema_errors_use_exit_code_two(tmp_path, capsys):
    assert main(["--root", str(tmp_path), "--format", "json", "init"]) == 0
    capsys.readouterr()
    policy = tmp_path / "engineering/policies/architecture.yaml"
    policy.write_text("schema_version: 1\nforbidden_dependencies: []\nunknown: true\n", encoding="utf-8")
    assert main(["--root", str(tmp_path), "--format", "json", "policy", "validate"]) == 2
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "error"
    assert any(item["code"] == "EPE-POLICY-INVALID" for item in result["diagnostics"])

    task = tmp_path / "bad-task.yaml"
    task.write_text(
        "schema_version: 1\nid: TASK-001\ntype: feature\nobjective: test\nacceptance: [ok]\n"
        "risk: low\ntarget_entities: [CLASS-001]\nunknown: true\n",
        encoding="utf-8",
    )
    assert main(["--root", str(tmp_path), "--format", "json", "task", "create", "--file", "bad-task.yaml"]) == 2
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "error"
    assert any(item["code"] == "EPE-TASK-UNKNOWN-FIELD" for item in result["diagnostics"])

    task = tmp_path / "valid-task.yaml"
    task.write_text(
        "schema_version: 1\nid: TASK-VERIFY\ntype: feature\nobjective: test\nacceptance: [ok]\n"
        "risk: low\ntarget_entities: [CLASS-001]\n",
        encoding="utf-8",
    )
    assert main(["--root", str(tmp_path), "--format", "json", "task", "create", "--file", "valid-task.yaml"]) == 0
    capsys.readouterr()
    verification = tmp_path / "engineering/policies/verification.yaml"
    verification.write_text(
        "schema_version: 1\nchecks:\n  - id: bad-timeout\n    command: [python, -c, pass]\n    timeout: invalid\n",
        encoding="utf-8",
    )
    assert main(["--root", str(tmp_path), "--format", "json", "verify", "TASK-VERIFY"]) == 2
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "error"
    assert any(item["code"] == "EPE-VERIFY-CONFIG" for item in result["diagnostics"])

    assert main(["--root", str(tmp_path), "--format", "json", "changeset", "transition", "BAD-ID", "activate"]) == 2
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "error"
    assert result["diagnostics"][0]["code"] == "EPE-CHANGESET-ID"
    assert main(["--root", str(tmp_path), "--format", "json", "changeset", "lease", "inspect", "BAD-ID"]) == 2
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "error"
    assert result["diagnostics"][0]["code"] == "EPE-CHANGESET-ID"
