# BTAE MCP integration

The BTAE source repository ships a stdio MCP wrapper at `mcp/btae_server.py`, and the `btae-epe` package installs the console entrypoint `btae-mcp` (`epe.adapters.mcp_server:main`). The server has no external MCP SDK dependency, but it imports EPE modules and therefore needs either the installed package or the BTAE checkout on `PYTHONPATH`. The installed skill contains only its agent metadata, references, scripts, and templates; it does not vendor `mcp/` or `src/epe/`. Install `btae-epe` from a BTAE checkout (see [SKILL.md](../SKILL.md) §0) or point the host at a checkout before registering the server.

It exposes only read-oriented planning and validation operations:

| MCP surface | Purpose |
| --- | --- |
| `btae_project_context` | Assemble bounded C0–C2 project context and source provenance. |
| `btae_design_plan` | Produce a draft BTAE workflow, traceability chain, artifacts, and gates. |
| `btae_validate_project` | Run existing read-only EPE policy/registry/architecture checks. |
| `btae://charter` | Repository `AGENTS.md`. |
| `btae://spec` | BTAE technical specification. |
| `btae://architecture/overview` | Overall architecture design. |
| `btae://workflow/{feature,bugfix,refactor,exploration}` | Machine workflow requirements. |

The server must be registered as a stdio MCP server with the repository root supplied through `BTAE_ROOT` or the tool's `root` argument. `BTAE_ROOT` is also the default for resources; when calling tools for a different target project, pass that project as the tool's `root` argument.

`btae_project_context` assembles sources from BTAE's own layout (`AGENTS.md`, `docs/intent/*`, `docs/architecture/*`, `plans/active/*`). In any other repository it returns `status: incomplete` with an empty `sources` list; that is not an error, and the skill then falls back to the repo-native path in `SKILL.md` §0. Provide `root` for the target project so validation inspects the right tree.

`btae_validate_project` shells out to the target project's `epe`. When EPE is not importable or the project is not initialised, it returns `status: error` with per-check `exit_code` and `stderr`, instead of a misleading `checked`. Either state means the repo-native checks from the [verification matrix](verification.md) are the actual evidence.

## Codex

A Codex config entry from a BTAE checkout is:

```toml
[mcp_servers.btae]
type = "stdio"
command = "/usr/bin/python3"
args = ["/absolute/path/to/BTAE/mcp/btae_server.py"]
env = { BTAE_ROOT = "/absolute/path/to/BTAE" }
```

If `btae-epe` is installed in that checkout's virtual environment, the installed entrypoint can be used instead:

```toml
[mcp_servers.btae]
type = "stdio"
command = "/absolute/path/to/BTAE/.venv/bin/btae-mcp"
args = []
env = { BTAE_ROOT = "/absolute/path/to/BTAE" }
```

## DSH

DSH connects stdio servers through `@deepseek-ai/dsh-mcp-client`. Add this entry to the profile's `cordis.patch.yml`, or save it as a file and launch with `dsh <profile> --patch /abs/path/btae-mcp.yml`:

```yaml
- insert:
    - id: btae-mcp
      name: '@deepseek-ai/dsh-mcp-client'
      config:
        serverName: btae
        transport: stdio
        command: /absolute/path/to/BTAE/.venv/bin/btae-mcp
        args: []
        env:
          BTAE_ROOT: /absolute/path/to/BTAE
        cwd: /absolute/path/to/BTAE
```

Open a new DSH session and wait for initial discovery. DSH namespaces tools as `mcp__<serverName>__<rawName>`, so the advertised names are `mcp__btae__btae_project_context`, `mcp__btae__btae_design_plan`, and `mcp__btae__btae_validate_project`. A stdio MCP command runs as a local child process with your user permissions outside DSH's sandbox; register only commands you trust. DSH's Connectors UI can also manage custom MCP servers; use the same command, args, env, and cwd fields.

The MCP entry is an aid for context and planning. It does not replace `epe check`, design approval, ChangeSet scope checks, CI, or host authorization. Do not expose secrets or add write tools without a separately designed contract and gate.
