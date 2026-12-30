# Headless Orchestrator

让一个高能力模型做规划和审查，把大量重复工作交给低成本 agent 在后台执行。适用于需要产出几十到几百个文件、做批量研究或大规模生成的场景。

上游仓库：[ANGELBERRIOS23/headless-orchestrator](https://github.com/ANGELBERRIOS23/headless-orchestrator)，MIT 许可，本目录内容收录自上游并保留原作者归属。

## 分工

| 角色 | 职责 |
|------|------|
| 主控 agent（如 Claude / Opus） | 拆分任务、定义交付物、审查质量、纠偏 |
| 执行 agent（如 DeepSeek Flash、Codex） | 在无头模式下逐个产出交付物 |

用户只和主控 agent 对话。

## 能力

- 六道启动前置检查：范围、素材来源、校验器、订阅模型、内存容量、断点续跑
- 每次调用只产出一个交付物，避免 agent 在中途耗尽步数
- `.done` 标记配合 `mkdir` 原子锁，中断后重跑可跳过已完成部分
- 监控交付物数量而非进程存活，24 分钟无产出即判定卡死
- 支持同时混用 opencode、Codex CLI、Command Code、Antigravity 等多种执行端
- 通过 SQLite 查询统计每个 agent 的费用和 token 消耗
- 在脚本层面拦截可能走个人 API 计费的模型名
- 收录 28 条来自实际生产事故的经验，含测量数据

## 使用

在 Codex、Claude 或 OpenCode 中描述需求，例如“用 10 个 opencode agent 把计划里的文件全部生成出来，走订阅额度，跑一晚上”。Skill 会先做前置检查，确认六项都通过后才启动执行端。

基本调用形式：

```bash
opencode run --dir <project> -m <provider/model> --variant max --auto \
  --print-logs --log-level INFO --title "<label>" "<instruction>" \
  > output.out 2> output.log < /dev/null
```

## 权限说明

执行端以 `--auto`、`--yolo --trust`、`--dangerously-skip-permissions` 这类全自动模式运行，不会逐次请求确认。这是无人值守批处理的工作前提。工作范围的约束靠 `--dir` 限定目录，并在项目的 `AGENTS.md` 中写明只读路径和禁止操作。

## 目录

```
headless-orchestrator/
├── SKILL.md                              # 主流程、前置检查和监督方式
├── references/
│   ├── orchestrator-pattern.md           # 完整可续跑调度脚本（bash + PowerShell）
│   ├── harnesses.md                      # 各执行端的调用方式和配额计算
│   ├── safe-operation.md                 # 成本估算、费用监控、写入隔离
│   ├── diagnostics.md                    # 通过 SQLite 排查运行状况
│   ├── lessons-base.md                   # 经验 1-19：批量、续跑、诊断
│   └── lessons-audit.md                  # 经验 20-28：数据集与语料审计
└── LICENSE
```

## 依赖

需要本机已安装并登录至少一个执行端（opencode、Codex CLI、Command Code 或 Antigravity）。费用统计功能依赖 opencode 的本地 SQLite 数据库。
