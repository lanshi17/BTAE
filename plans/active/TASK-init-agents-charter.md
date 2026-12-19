# TASK-init-agents-charter：epe init 引导根 AGENTS.md

- 类型：Governance/Tooling；中风险；涉及 MOD-008、MOD-009；依据 PRD-001、SPEC-BTAE §8、AC-01。
- 范围：初始化实现、随包模板、验收测试与初始化相关规格文档；不改动现有用户 `AGENTS.md` 或其他治理目标冲突行为。
- 设计：根 `AGENTS.md` 缺失时从随包 `epe.data.templates` 模板创建带草案标记的骨架；已存在普通文件时字节不变并报入 `data.skipped`；符号链接与非普通文件路径阻断且零写入；其余初始化目标继续按内容冲突阻断并执行失败回滚。模板与 Skill 模板共享核心章节，防止权威入口结构漂移。
- 追溯：PRD-001 → SPEC-BTAE §8 / AC-01 → MOD-008 / MOD-009 → `src/epe/cli.py` 的 `cmd_init`、`src/epe/data/templates/AGENTS.md` → `tests/acceptance/test_cli.py`、`tests/acceptance/test_wheel_runtime.py`。
- 验收：首次 init 创建草案并记入 `created`；重复 init 及已有自定义 AGENTS.md 均原样保留并记入 `skipped`；符号链接与非普通文件路径阻断且零写入；存储故障回滚不残留本次创建的 AGENTS.md；模板随 wheel 打包。
- 本地验证：`PYTHONUSERBASE=/home/lanshi/.local PYTHONPATH=src python3 -m pytest -q -o addopts=''`，372 passed；wheel 内容检查包含 `src/epe/data/templates/AGENTS.md`；`git diff --check` 通过。状态 draft。
