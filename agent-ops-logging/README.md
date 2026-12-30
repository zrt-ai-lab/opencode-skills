# Agent Ops Logging

为后端服务接入 agent 可读的运维日志。接入后，agent 和运维人员只看日志就能回答一次请求的完整链路：哪个请求、谁发起、做了什么、调用了哪些外部系统、结果如何、错在哪。

## 适用场景

- 给服务加日志，或改造现有后端日志
- 让 agent 能按 `request_id` 查询请求全链路
- 记录外部 API 调用的完整 URL、参数和响应
- 给用户写操作接入审计日志
- 统一日志脱敏规则，保留可查片段

## 能力

- 自动识别语言与技术栈，按仓库文件判断后选用对应参考实现
- 请求关联：入口中间件生成 `request_id`，写入 context，响应头返回 `X-Request-ID`
- 入站访问日志：单行 JSON，记录 URL、query、请求体、响应体、状态、耗时和业务结果
- 出站调用日志：HTTP、WebSocket、RPC、SDK 调用统一记录，并通过同一个 `request_id` 串联
- 局部脱敏：敏感字段保留前后片段，中间用 `******` 替代，字段名保留
- 日志落盘、轮转和保留策略
- 存量项目迁移手册和验收清单

## 语言支持

| 语言 | 参考实现 |
|------|---------|
| Go / Gin / zap | 完整参考实现，见 [references/go-patterns.md](references/go-patterns.md) |
| Node.js、Python、Java | 示例，见 [references/language-examples.md](references/language-examples.md) |
| .NET、PHP、Rust 及其他 | 按同一字段契约实现 |

## 使用

在 Codex、Claude 或 OpenCode 中描述需求即可，例如“给这个服务加日志，让 agent 能按 request_id 查全链路”。Skill 会按以下顺序执行：

1. 识别技术栈，盘点现有 logger、中间件、HTTP 客户端和脱敏逻辑
2. 定义字段契约、请求头名、截断上限和掩码规则
3. 接入入口中间件、context-aware 日志方法和入站访问日志
4. 迁移业务日志到 context-aware 方法
5. 出站请求透传 `X-Request-ID`，外部调用接入统一日志包装，写操作审计复用 `request_id`
6. 补测试，跑格式检查、静态检查、构建和测试
7. 更新字段字典、排查手册和 CHANGELOG

Go 项目可以用扫描脚本先评估改造量：

```bash
go run scripts/audit_logging.go /path/to/repo
```

脚本统计日志调用总量、可迁移到 context 的调用、字符串拼接式日志和敏感字段直接输出的数量。

## 目录

```
agent-ops-logging/
├── SKILL.md                              # Agent 执行流程和验收标准
├── references/
│   ├── log-contract.md                   # 字段契约与字段字典
│   ├── go-patterns.md                    # Go / Gin / zap 参考实现
│   ├── language-examples.md              # Node / Python / Java 示例
│   ├── migration-playbook.md             # 存量项目迁移手册
│   ├── security-masking.md               # 脱敏规则
│   └── acceptance-checklist.md           # 验收清单
├── templates/
│   ├── field-dictionary.md               # 字段字典模板
│   └── access-log.md                     # 访问日志样例
└── scripts/
    └── audit_logging.go                  # Go 项目日志扫描
```

## 依赖

无需外部依赖。扫描脚本需要 Go 环境，其他语言用 `rg` 或对应语言的 AST 工具统计同等指标。
