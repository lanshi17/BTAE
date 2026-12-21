# BTAE / EPE

[English](README.md) | [简体中文](README.zh-CN.md)

This repository contains the MVP of the local Engineering Protocol Engine for BTAE (Bottom-Up Traceable Agentic Engineering). The implementation lives in `src/epe/`, the authoritative design and specifications in `docs/`, and the machine-readable constraints in `engineering/`.

## Project Positioning

BTAE is an engineering method that lets AI agents evolve software under design, contract, scope, and evidence; EPE is its local protocol engine. BTAE defines how to organize engineering knowledge, how to establish bidirectional traceability, how to distinguish unknown from passed, and how to govern changes. EPE turns those constraints into entity registration, parsing, dependency graphs, architecture checks, a verification runner, Evidence, and completion gates.

In practice, the repository answers four maintenance questions when an individual or a team uses coding agents to modify code continuously:

- Which requirement, design, or contract does this change rely on?
- Which modules, classes, interfaces, tests, and scopes does it affect?
- Are the current architecture, mappings, and verification facts still consistent with the design?
- Is "done" backed by traceable evidence for the current inputs, versions, and environment?

It fits single-repository, Python-first projects that want to adopt these controls incrementally. It is not a platform that generates business code automatically, and it does not treat agent self-reports, test counts, or the local CLI as proof of approval, host isolation, or method benefit. See [Project positioning and usage](docs/architecture/project-positioning.md) for the full positioning, typical scenarios, capability matrix, and boundaries.

## Architecture Overview

The figure shows the target architecture of BTAE / EPE: the seven engineering responsibility layers, the governance plane, the engineering knowledge graph, and the logical modules. It is a design draft and does not mean that every target capability or host integration is implemented; the seven layers do not impose a waterfall execution order.

![BTAE / EPE target architecture](docs/architecture/figures/btae-target-architecture.svg)

Download the [editable draw.io diagram](docs/architecture/figures/btae-target-architecture.drawio) or the [PDF version](docs/architecture/figures/btae-target-architecture.pdf). The design rationale and the module boundaries are in [Architecture overview](docs/architecture/overview.md) and [Modules and dependency boundaries](docs/architecture/boundaries.md).

The local regression record is the [2026-11-23 local review](reports/acceptance/local-regression-20261123.md), the remote execution record is the [2026-11-23 GitHub Actions review](reports/acceptance/remote-ci-20261123.md), the branch governance record is the [2026-11-23 remote branch governance review](reports/acceptance/remote-governance-20261123.md), and the per-package boundaries are in the [Local MVP completion audit](reports/acceptance/local-mvp-completion-audit-20261122.md). The current code baseline passes both local and GitHub Actions checks; `master` has protection rules configured, while real Hermes permissions remain unverified.

## Coding Agent Entry Points

The repository ships the [BTAE Coding Agent Skill](skills/btae-coding-agent/SKILL.md) and a read-only `btae` stdio MCP entry point. The MCP exposes `btae_project_context`, `btae_design_plan`, `btae_validate_project`, plus constitution, specification, architecture, and workflow resources, so a coding agent assembles BTAE context and drafts a traceable plan before modifying code. Configuration examples and boundaries are in the [MCP integration guide](docs/integrations/btae-coding-agent.md); these entry points grant no approval, write isolation, or host permissions.

## Local Usage

For MVP onboarding and failure recovery, see the [User guide](docs/standards/user-guide-mvp.md) and the [Recovery runbook](docs/standards/runbook-recovery.md).

### Installation

Create a virtual environment in the repository directory so the system Python stays untouched:

```bash
cd /mnt/data/Projects/Systems/01_btae
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[test]'
epe --version
```

Installation makes the `epe` and `btae-mcp` commands available. If you only need the CLI, you can skip installation and use the `PYTHONPATH=src` form below.

### Quick Skill Installation

To install only the Skill:

```bash
npx skills add lanshi17/BTAE --skill btae-coding-agent -g -y
```

To install into the current project rather than the user directory, drop `-g`:

```bash
npx skills add lanshi17/BTAE --skill btae-coding-agent -y
```

To install from the local working tree (useful after editing the Skill):

```bash
npx skills add . --skill btae-coding-agent -g -y
```

### Starting the BTAE MCP

The installed stdio MCP service:

```bash
cd /mnt/data/Projects/Systems/01_btae
BTAE_ROOT="$PWD" .venv/bin/btae-mcp
```

From the source tree, without installation:

```bash
cd /mnt/data/Projects/Systems/01_btae
BTAE_ROOT="$PWD" python3 mcp/btae_server.py
```

The MCP service speaks JSON-RPC over stdin/stdout; the MCP client sends `initialize` after startup. Quick smoke test:

```bash
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18"}}' \
  | BTAE_ROOT="$PWD" .venv/bin/btae-mcp
```

To let Codex discover the Skill automatically, link the repository Skill into the user Skill directory (keep and merge manually if the directory already exists):

```bash
codex_home="${CODEX_HOME:-$HOME/.codex}"
mkdir -p "$codex_home/skills"
ln -s "$PWD/skills/btae-coding-agent" "$codex_home/skills/btae-coding-agent"
```

Then add the following MCP configuration to `~/.codex/config.toml`, replacing the paths with the real repository directory:

```toml
[mcp_servers.btae]
type = "stdio"
command = "/absolute/path/to/01_btae/.venv/bin/btae-mcp"
args = []
env = { BTAE_ROOT = "/absolute/path/to/01_btae" }
```

On startup the client calls `btae_project_context`, then `btae_design_plan`, and calls `btae_validate_project` before implementation completes. Full tools, resources, and permission boundaries are in the [MCP integration guide](docs/integrations/btae-coding-agent.md).

The Skill package itself contains no `mcp/` or `src/epe/`; the MCP command must point at a BTAE checkout or at an installed `btae-epe` entrypoint. The integration guide includes the DSH registration example and notes that DSH exposes the tools as `mcp__btae__btae_project_context` and similar names.

Without installing into the system environment, use `PYTHONPATH=src`:

```bash
PYTHONPATH=src python -m epe.cli --format json init
PYTHONPATH=src python -m epe.cli inspect
PYTHONPATH=src python -m epe.cli graph build
PYTHONPATH=src python -m epe.cli --format json graph path SRC-src/epe/cli.py SRC-src/epe/core/models.py --direction out --budget 100
PYTHONPATH=src python -m epe.cli --format json changeset conflicts
PYTHONPATH=src python -m epe.cli --format json changeset lease inspect CHANGE-001
PYTHONPATH=src python -m epe.cli --format json audit verify
PYTHONPATH=src pytest -q
```

Once a task is linked to a ChangeSet, fill in `engineering/templates/changeset.yaml` and run `epe changeset create --file PATH` to register the current scope baseline. The completion check compares additions, modifications, and deletions after the baseline; audit directories, caches, virtual environments, and reports are outside the comparison — see [Governance module design](docs/modules/governance/README.md) for the exact boundary.

Before multiple agents start editing, run `epe changeset conflicts` to query potential scope overlap across planned/active ChangeSets; the command only reports conservative candidates and provides no locking or host isolation.

Participants following the EPE protocol can manage short-lived local leases with `epe changeset lease acquire|renew|release|inspect`; expired leases can be recovered, but they do not constitute OS-level or host write isolation.

`epe graph path` returns the shortest path with original edge evidence over a fresh graph snapshot; `--direction`, `--relation`, and `--budget` bound the search. Inferred, low-confidence, or unknown-origin paths are marked `candidate`; a missing path does not prove that no dependency exists in the project.

When a design is missing, run `epe design create CLASS-001` (or another supported entity prefix) to generate a draft template; the command never overwrites existing files. Contract designs use the `CONTRACT-` prefix and YAML Schema fields, and approvals must be signed with a configured trusted SSH public key.

Tasks transition under constraints with `epe task transition TASK-001 activate|complete|abort`; bugfix/refactor/exploration require reproduction, baseline, or hypothesis fields respectively. On completion the system re-runs the read-only composite gate and does not accept caller-reported pass results.

Approval import appends local hash-chain audit events, checkable with `epe audit verify`; this detects tampering but does not replace remote immutable auditing or host permission protection.

Use `epe --format json policy validate` to check architecture, verification, and workflow configuration before running a task. JSON mode emits one `CommandResult` object; default text prints a status line plus data.

Architecture policy `exceptions` may only reference `ADR-*` entities that are `design_status: approved` in the registered snapshot and still within their review deadline, and must match both the rule ID and the `from`/`to` scope of the current dependency edge. Exceptions that miss the scope do not appear in `exceptions_applied`, and the original rule stays in force; if the ADR status, review deadline, or policy structure is invalid, the command returns `error`. `epe architecture diff` keeps the same application record in `expected_architecture`.

You can also run `pip install -e .` inside the virtual environment and then use the `epe` command directly. `epe init` creates missing governance configuration plus a root `AGENTS.md` draft when absent, reports it in `data.skipped` without modifying bytes when a regular `AGENTS.md` already exists, and returns `blocked` before writing when other targets conflict, never overwriting existing files. It creates the missing storage and `engineering/contracts` directories, adds a missing `.gitignore` with `.engineering/` (or warns without rewriting an existing `.gitignore` that lacks the rule), and accepts `--project-id PROJ-...`; without that flag it derives the ID from the project directory or preserves an existing valid value. Template defaults stay drafts: `approval.yaml` uses `decision: pending` and `adr.md` uses `design_status: draft`.

Runtime policy schemas ship with the wheel, so an installed `epe policy validate` does not depend on the `engineering/schemas` directory of the current source repository.

The current MVP supports entity/relation parsing, Python AST and mappings, basic dependency graphs, architecture validation, task registration, ChangeSet baselines, design generation and contract validation, signed approvals, authorized check execution, Evidence freshness, and composite `check`. It also provides graph-based explainable `impact analyze`, incremental plans, and C0–C2 `context resolve` with invalidation caching and no external semantic service. Hermes ACP currently provides only restricted exploration sessions: ordinary requests are read in a single thread, streaming `session/update` can be received, empty MCP child sessions can be created and requests routed between registered parent/child sessions, and closing a session wakes waiters; the bridge transport also supports nonce-bound SSH capability attestation, but real Hermes ACP does not provide that proof automatically. These capabilities grant no host identity, write isolation, tool permissions, or EPE operations. No host filesystem isolation is configured yet.

Capability status and boundaries are in the [Host capability matrix](docs/modules/adapters/host-capability-matrix.md). `local-cli` accepts only read-only `verify` requests; the Hermes bridge must explicitly provide argv and complete the capability handshake, and declarations without signed proof stay `handshaken-untrusted`. ACP provides only restricted session transport under POSIX; real host identity, tool permissions, write isolation, cross-platform semantics, and remote immutable auditing remain incomplete.

CLI JSON output follows `engineering/schemas/command-result.schema.json`, with exit codes: 0 success, 1 gate blocked, 2 argument/configuration error, 3 execution or storage failure, 4 unsupported command, 5 write conflict.

The project does not equate implementation status with validated method effectiveness. The benefit, recall, and cost metrics in the PRD still require independent pilots and acceptance records.

The full local regression is `PYTHONPATH=src pytest -q -o addopts=''`; the wheel installation outside the source tree, the CI run, and the branch governance evidence are recorded in the [Release regression record](reports/acceptance/wheel-regression-20261123.md), the [Remote CI review](reports/acceptance/remote-ci-20261123.md), and the [Remote governance review](reports/acceptance/remote-governance-20261123.md). Tests and fixtures prove only the recorded local scenarios and do not replace real host permissions, independent impact-labeled sets, or long-term pilots.

## Paper and Citation

The BTAE method design and its EPE reference implementation are described in the following preprint:

> Zhengshuai Yang, Changyun Li. *BTAE: Bottom-Up Traceable Agentic Engineering via Deterministic Knowledge Graphs and Four-Dimensional Epistemic Governance.* arXiv:2611.40640 [cs.SE], 2026. <https://arxiv.org/abs/2611.40640>

```bibtex
@misc{yang2026btae,
  title  = {BTAE: Bottom-Up Traceable Agentic Engineering via Deterministic
            Knowledge Graphs and Four-Dimensional Epistemic Governance},
  author = {Yang, Zhengshuai and Li, Changyun},
  year   = {2026},
  eprint = {2611.40640},
  archivePrefix = {arXiv},
  primaryClass  = {cs.SE},
  doi    = {10.48550/arXiv.2611.40640},
  url    = {https://arxiv.org/abs/2611.40640}
}
```

The paper formalizes BTAE's methodology, its four-dimensional epistemic state, and a soundness argument for the governance gates, and reports reproducible experimental evidence; this repository is the EPE reference implementation described in the paper.
