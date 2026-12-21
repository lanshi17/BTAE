# TASK-skill-init-ux-feedback：BTAE Skill 与 EPE 初始化反馈修复

- 类型：Governance/Tooling；T2；涉及 MOD-008 CLI、MOD-009 Adapters 与 `skills/btae-coding-agent`；依据 SPEC-BTAE §8、AC-01、AC-09 与本次使用反馈。
- 范围：Skill 模式/安装/非 Git/模板/提交文档、文档链接检查器、`epe init` 默认值、`.gitignore`、项目标识与目录创建、`epe --version`、相关测试与说明文档；不改变证据/审批门禁语义。
- 设计：
  - Skill 补 EPE 发现/安装、DSH MCP 注册、非 Git/多仓库与 `git check-ignore` 退出码、运行时版本来源、bootstrap 提交/证据语义与模板优先级；MCP 文档不再暗示 Skill 内含 `mcp/`。
  - `epe init` 支持 `--project-id`（省略时保留已有有效值或从目录名派生），创建 `engineering/contracts` 与缺失的 `.gitignore`（已有缺规则只警告），审批/ADR 模板默认 `pending`/`draft`。
  - 文档检查器跳过命令相对的 `./`、`../` token，并修复 `id:`/`task_id:` 等键行的 ID 声明解析。
  - 明确 `--format json` 输出单个 CommandResult；补 `epe --version`。
- 追溯：SPEC-BTAE §8 → MOD-008 `src/epe/cli.py`、MOD-009 `src/epe/adapters/repository.py`、`skills/btae-coding-agent/SKILL.md`、`skills/btae-coding-agent/scripts/check-docs-links.py` → `tests/acceptance/test_cli.py`、`tests/acceptance/test_policy_validate.py`、`tests/integration/test_skill_docs_checker.py`。
- 验收：init 派生/显式项目标识且非法值零写入；已有 `.gitignore` 不改字节且缺失规则产生 warning；模板不预填 approved/reviewed；`epe --version` 成功；policy JSON 为单一对象；`./`/`../` 不误报且缺失仓库路径仍报错；`--check-ids` 支持标题、键行与裸 ID 声明；修改的文档通过链接检查。
- 本地验证：`PYTHONPATH=src .venv/bin/python -m pytest -q -o addopts=''`，381 passed；对全部修改文档运行 `check-docs-links.py --root . ...`，12 files ok；`git diff --check` 通过；`epe --version` 输出 `epe 0.1.0`。状态 draft。
