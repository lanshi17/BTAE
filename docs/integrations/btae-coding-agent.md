# BTAE Coding Agent MCP 入口

本仓库提供一个依赖最小（无额外 MCP SDK）的 stdio MCP 入口，让 coding agent 在设计和修改代码前读取 BTAE 章程、规格和架构上下文，并生成草案设计计划。源码树入口为 `mcp/btae_server.py`，安装包 `btae-epe` 提供 console entrypoint `btae-mcp`。入口不写入权威文件、不授予审批或宿主权限。

## 暴露的能力

| 名称 | 作用 | 副作用 |
| --- | --- | --- |
| `btae_project_context` | 按目标和变更类型装配有限的 C0–C2 来源 | 只读 |
| `btae_design_plan` | 返回任务字段、追溯链、所需工件和门禁草案 | 只读 |
| `btae_validate_project` | 调用已有 `epe policy validate`、`inspect` 和可用的架构校验 | 只读；不重建图 |
| `btae://charter` / `btae://spec` | 提供权威章程和规格资源 | 只读 |
| `btae://architecture/*` / `btae://workflow/*` | 提供架构与工作流机器来源 | 只读 |

## EPE 发现与安装

`epe` 与 `btae-mcp` 来自 `btae-epe` 包，源码仓库为 `https://github.com/lanshi17/BTAE`。通过 `npx skills add` 安装的 Skill 只包含 [skills/btae-coding-agent](../../skills/btae-coding-agent) 下的模板、参考和脚本，不包含 `src/epe/` 与 `mcp/`。

先探测再声明可用：

```bash
command -v epe && epe --version
python -m pip show -f btae-epe
```

已有 BTAE checkout 时，也可用 `PYTHONPATH=src python -m epe ...`。若 `BTAE_ROOT`、工作区 remote 或已有安装都找不到源码位置，向用户确认，不要扫描整个文件系统。

仅在用户要求或引导流程需要时，从 BTAE checkout 安装：

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[test]'
```

该命令提供 `epe` 和 `btae-mcp`。未安装且未获准安装时，继续使用 repo-native 路径并明确说明未运行 EPE 命令。

## Codex 配置

### 快速安装 Skill

从 GitHub 安装到用户级 agent 目录：

```bash
npx skills add lanshi17/BTAE --skill btae-coding-agent -g -y
```

从当前本地仓库安装：

```bash
npx skills add . --skill btae-coding-agent -g -y
```

`-g` 表示用户级安装；去掉它即可安装到当前项目。`--skill btae-coding-agent` 避免把仓库中的其他 Skill 一并安装，`-y` 用于非交互环境。

将下面的绝对路径替换为本仓库路径后，加入 `~/.codex/config.toml`：

```toml
[mcp_servers.btae]
type = "stdio"
command = "/usr/bin/python3"
args = ["/absolute/path/to/01_btae/mcp/btae_server.py"]
env = { BTAE_ROOT = "/absolute/path/to/01_btae" }
```

已安装 `btae-epe` 时，也可把 `command` 改为 checkout 虚拟环境中的 `bin/btae-mcp` 并把 `args` 置空。`mcp/btae_server.py` 只存在于 BTAE 源码树；仅有 Skill 时必须先找到或安装 `btae-epe`。

## DSH 配置

DSH 通过 `@deepseek-ai/dsh-mcp-client` 连接 stdio MCP 服务。把以下 patch 加入 profile 的 `cordis.patch.yml`，或保存为文件后用 `dsh <profile> --patch /abs/path/btae-mcp.yml` 启动：

```yaml
- insert:
    - id: btae-mcp
      name: '@deepseek-ai/dsh-mcp-client'
      config:
        serverName: btae
        transport: stdio
        command: /absolute/path/to/01_btae/.venv/bin/btae-mcp
        args: []
        env:
          BTAE_ROOT: /absolute/path/to/01_btae
        cwd: /absolute/path/to/01_btae
```

新建 DSH 会话并等待初始工具发现完成。DSH 以 `mcp__<serverName>__<tool>` 暴露工具，因此实际名称是 `mcp__btae__btae_project_context`、`mcp__btae__btae_design_plan` 和 `mcp__btae__btae_validate_project`。目标项目不同于 BTAE checkout 时，在工具参数中传入目标 `root`。stdio 子进程以当前用户权限在 DSH 沙箱外运行，只登记可信命令；DSH Connectors UI 也可用相同的 command/args/env/cwd 字段登记。

## 使用顺序

1. 先调用 `btae_project_context`，提供 objective、change_type 和 target_entities；目标项目不在 `BTAE_ROOT` 时同时传入 `root`。
2. 再调用 `btae_design_plan`，把结果保存为仓库中的 draft Task/Plan，并补齐实际实体 ID、ChangeSet 范围和验收条件。
3. 设计明确后才修改实现；完成前调用 `btae_validate_project`。
4. 真实测试、Evidence、审批和最终门禁仍由仓库 EPE CLI 与 CI 负责，MCP 结果不能替代它们。

Skill 入口位于 [`skills/btae-coding-agent`](../../skills/btae-coding-agent)，可复制到目标 agent 的 skills 目录或用 `$btae-coding-agent` 显式调用。

## 两种运行模式

Skill 启动时先查看宿主的工具列表。`btae_project_context`（或宿主命名空间版本，如 DSH 的 `mcp__btae__btae_project_context`）不在列表中就不要调用，直接记录 `repo-native`；在列表中则调用一次，并把结果写进任务记录：

- `mcp`：工具返回有界来源（仅限 BTAE 自身仓库布局）时使用。
- `repo-native`：工具缺失、未配置、调用报错，或返回 `status: incomplete` 且无来源（普通目标仓库的常态）时使用降级路径：`AGENTS.md` + 模块文档 + `git status/diff` 替代上下文，任务记录模板替代设计草案，仓库原生类型/测试/lint 替代 `btae_validate_project`。

记录格式为 `Tooling: mcp | repo-native (client=<agent runtime> <version>, date=<YYYY-MM-DD>)`；`client` 是 agent runtime 的名称和版本，不是模型厂商。版本取实际承载会话的 runtime CLI 输出（如 `codex --version`、`claude --version`、`dsh --version`、`omp --version`），不取 `package.json`；若 `dsh --version` 与 `$DSH_INSTALL_DIR/package.json` 不一致，记录 CLI 值并注明差异，无法取得时写 `unknown` 及检查来源。

Git 规则：`git check-ignore -v` 对已忽略路径返回 0 并打印规则，对未忽略的可提交路径返回 1，对非 Git 仓库或致命用法错误返回 128；128 不是忽略/未忽略判断。`git rev-parse --show-toplevel` 在非 Git 工作区也返回 128：不要自动 `git init`，先确认任务是针对某个已有子仓库、需要选择仓库，还是需要在用户授权后于目标项目根执行 `git init -b main`。跨多个仓库或无法判定时向用户提问并将依赖 Git 的提交/证据步骤标为 blocked；无 Git 时明确记录 commit/base 不可用。

MCP 只提供上下文与草案，不构成批准、写入隔离、宿主信任或门禁通过。

## 目标仓库引导（`/init`）

引导本身按 `Type: governance`、`Tier: T2` 记录，但在 EPE 尚未建立时属于 pre-EPE 例外：不要为脚手架编造 `TASK-`、`CHANGE-` 或 `EVIDENCE-` 记录，也不要声称已批准；在报告中记录实际命令、创建/跳过文件和检查结果。若仓库已有 EPE 治理或用户要求受治理任务，则按仓库任务记录流程处理。

模板优先级：目标仓库已安装并使用 EPE 时，以 `epe init` 生成的 `engineering/templates/` 为准（`task.yaml`、`changeset.yaml`、`approval.yaml`、`evidence.yaml`、`adr.md` 和设计模板），不要把 Skill 模板复制覆盖；仅在 EPE 缺失的 repo-native 回退路径中使用 Skill 附带的最小模板 [AGENTS.md](../../skills/btae-coding-agent/templates/AGENTS.md)、[SPEC.md](../../skills/btae-coding-agent/templates/SPEC.md)、[task-record.md](../../skills/btae-coding-agent/templates/task-record.md) 和 [ADR.md](../../skills/btae-coding-agent/templates/ADR.md)，并放入仓库已有的规划/规格位置（无既有约定时才新建 plans 目录）。之后安装 EPE 时，保留 fallback 文档作为历史记录或显式迁移，不得静默删除或重复维护。

`epe init` 是“不创建空脚手架目录”的唯一明确例外：它创建 `engineering/{tasks,changesets,approvals,evidence,audit,contracts}/` 与 `.engineering/`。缺失根 `.gitignore` 时创建并写入 `.engineering/`；已有 `.gitignore` 缺少该规则时只给出警告、不改写原文件。Skill 本身不创建其他空目录。

项目标识：`epe init --project-id PROJ-...` 可显式指定；未指定时从项目目录名派生或保留已有有效 `project_id`。生成后可编辑 `engineering/epe.yaml` 的 `project_id`，并用 `epe --format json inspect` 复核。`epe --version` 输出 CLI 版本。

提交语义：引导不自动提交；仅在用户要求或仓库规则要求时提交，只暂存声明的引导文件，禁止 `git add -A`。若要求提交但 `git user.name` / `git user.email` 缺失，不要自行配置身份；保留未提交状态，报告失败命令、错误和“未创建 commit/证据”，不得声称已提交。引导创建的模板（如 `approval.yaml` 默认 `decision: pending`、`adr.md` 默认 `design_status: draft`）不是审批或评审记录。

## 变更分级与接管

- T1：单文件低风险，或纯文档且不改可执行面、契约、Schema 或权威内容；记录头部 + 目标 + 1 条验收 + 1 条检查，≤ 25 行。
- T2（默认）：多文件模块改动；修改 `AGENTS.md`、`SPEC`、ADR、协议本身或机器契约即使没有代码改动也属于 T2；新增或修改治理工具/检查器也属于 T2，且必须包含一个对故意错误输入失败的负向对照。
- T3：公共契约、Schema、数据库、安全边界或跨层架构改动，要求 ADR/设计批准记录、双端测试与指纹。

类型统一记为 `feature | bugfix | refactor | exploration | adoption | governance | tooling`；EPE 任务 Schema 只登记前四种工作流类型，治理/工具类工作在目标和写入范围中说明。

工作区已有未提交改动时走 adoption 流程：盘点 → 归属 → 基线检查 → 补缺 → 合并验证 → 按声明范围选择性提交，整树提交需用户确认。

验证命令矩阵与证据字段分别见 [verification.md](../../skills/btae-coding-agent/references/verification.md) 和 [evidence.md](../../skills/btae-coding-agent/references/evidence.md)。证据摘要使用固定字节格式（UTF-8 规范化 JSON：键排序、`,`/`:` 分隔、无空格、无尾随换行、非 ASCII 不转义）；证据记录和承载它的任务记录必须从自身 manifest 排除，`validity` 只锚定其余输入。`result` 由 `exit_code == expected_exit_code` 决定；负向对照显式写 `expected_exit_code`，不得用括号解释 `1 + passed`。artifact 使用仓库相对路径或持久 URL，临时文件标 `ephemeral: true` 且不能单独支撑门禁。纯文档改动运行检查器时，使用 `--root` 指定仓库根，无位置参数会扫描所有 Git 跟踪的 `*.md`（包括根与嵌套 README），未跟踪文件需显式传入；以 `./`、`../` 开头的反引号 token 按命令工作目录解释并被跳过；`--check-ids` 要求 ID 在标题、`id:`/`task_id:`/`changeset_id:`/`related:` 键行或裸 ID 行中声明。EPE 机器输出统一使用 `--format json`（单条 CommandResult）；默认 text 是状态行加数据，不是单一 JSON。CI 配置受保护时只提交 patch 提案并标注 `local-only`，不得直接修改。仅 BTAE 自身仓库存在 `engineering/schemas/evidence.schema.json`；其他仓库按该字段集记录即可，不要求创建该文件。
