"""Policy-derived risk floors and protected-path enforcement."""
from __future__ import annotations

from fnmatch import fnmatch
from typing import Any


_RISK_ORDER = {"low": 0, "medium": 1, "high": 2}
_DEFAULT_HIGH_RISK_PATHS = (
    "engineering/epe.yaml",
    "engineering/policies/**",
    "engineering/schemas/**",
    "engineering/contracts/**",
    "docs/architecture/**",
)


def max_risk(a: str, b: str) -> str:
    """Return the higher of two valid risk bands."""
    return a if _RISK_ORDER.get(a, 0) >= _RISK_ORDER.get(b, 0) else b


def _matches_path(path: str, pattern: str) -> bool:
    return fnmatch(path, pattern) or path == pattern or path.startswith(pattern.rstrip("/") + "/")


def effective_protected_paths(changeset: dict[str, Any] | None, config: dict[str, Any]) -> list[str]:
    """Merge ChangeSet protected globs with non-downgradeable config protected_paths."""
    cs_protected = list(changeset.get("protected", [])) if isinstance(changeset, dict) else []
    gov_protected = list((config.get("governance_policy") or {}).get("protected_paths", []))
    return list(dict.fromkeys([*cs_protected, *gov_protected]))


def derive_risk_floor(
    task: Any,
    registry: Any,
    config: dict[str, Any],
    *,
    modified_paths: list[str] | None = None,
    determined_blast_radius: int = 0,
    graph_incomplete: bool = False,
) -> dict[str, Any]:
    """Derive minimum required risk band from structural EKG facts and policy boundaries."""
    gov = config.get("governance_policy") or {}
    enforced = bool(gov.get("enforce_risk_floor", False))
    med_thresh = int(gov.get("medium_blast_threshold", 10))
    high_thresh = int(gov.get("high_blast_threshold", 50))
    high_paths = list(gov.get("high_risk_paths", _DEFAULT_HIGH_RISK_PATHS))
    declared_risk = str(getattr(task, "risk", "low"))
    target_entities = list(getattr(task, "target_entities", []) or [])
    changed = list(modified_paths or [])

    floor_risk = "low"
    reasons: list[str] = []

    def escalate(level: str, reason: str) -> None:
        nonlocal floor_risk
        floor_risk = max_risk(floor_risk, level)
        if reason not in reasons:
            reasons.append(reason)

    for eid in target_entities:
        entity = registry.get(eid) if registry is not None else None
        etype = getattr(entity, "type", None)
        if etype in {"Architecture", "Contract"} or str(eid).startswith(("ARCH-", "CONTRACT-")):
            escalate("high", "target_architecture_or_contract")
        elif etype == "Module" or str(eid).startswith("MOD-"):
            escalate("medium", "target_module_boundary")

    if any(_matches_path(path, pat) for path in changed for pat in high_paths):
        escalate("high", "high_risk_path_modified")

    if determined_blast_radius >= high_thresh:
        escalate("high", f"blast_radius>={high_thresh}")
    elif determined_blast_radius >= med_thresh:
        escalate("medium", f"blast_radius>={med_thresh}")

    if len(target_entities) > 1 or len(changed) > 3:
        escalate("medium", "multi_entity_or_wide_edit")

    if enforced and graph_incomplete:
        escalate("high", "incomplete_graph_fail_closed")

    downgraded = _RISK_ORDER.get(declared_risk, 0) < _RISK_ORDER[floor_risk]
    effective_risk = max_risk(declared_risk, floor_risk) if enforced else declared_risk
    return {
        "declared_risk": declared_risk,
        "floor_risk": floor_risk,
        "effective_risk": effective_risk,
        "enforced": enforced,
        "downgraded": downgraded,
        "determined_blast_radius": determined_blast_radius,
        "reasons": reasons,
    }
