# 存量项目迁移手册

## 0. 准备

- 确认项目有独立日志目录与轮转策略（按天/按大小、保留天数）。
- 确认敏感字段清单：Cookie、Authorization、Token、AK/SK、密码、Query Secret、URL 敏感参数。
- 先识别语言/框架/日志栈（见 SKILL.md 自动识别表）。
- 运行对应语言的扫描：
  - Go：`go run scripts/audit_logging.go /path/to/repo`
  - 其他语言：用 ripgrep/AST 工具统计日志调用总数、可加请求上下文的调用、字符串拼接式日志、敏感 key 直接输出。
- 无论哪种语言，统计口径一致：日志调用总数、可迁移到 context-aware 的调用、拼接式日志、敏感字段。

## 1. 定契约

按 `references/log-contract.md` 与 `templates/field-dictionary.md` 写出本项目字段字典：
- 请求头名（默认 `X-Request-ID`）
- 请求上下文存取方式（按语言命名，例如 Go 可用 `WithRequestID/RequestID`）
- 访问日志字段、业务日志公共字段、审计 trace 规则
- 脱敏规则（`references/security-masking.md`）

## 2. 框架层

1. 新增请求 ID 存取与 context-aware 日志（按语言实现，Go 可参考 [go-patterns.md](go-patterns.md) 的 `WithRequestID/RequestID` + `*Ctx` 函数）。
2. 访问日志中间件：
   - 生成/读取 `request_id`
   - 写 context、响应头
   - 记录访问日志（字段见 `templates/access-log.md`）
   - 确保它是第一个中间件
3. 鉴权中间件把当前请求 ID 写入用户补充信息/审计上下文（供审计使用）。

## 3. 业务日志迁移

1. 列出请求路径中可迁移的日志调用（能用请求上下文包装的）。
2. 按语言模式迁移到 context-aware 日志（Go `*Ctx`、Node child logger、Python contextvars、Java MDC 等）。
   - 跳过变量被遮蔽、匿名/后台/工具函数等拿不到请求上下文的调用。
3. 迁移后执行该项目对应命令（按语言/仓库约定）：
   - 格式检查、静态检查、构建、受影响包测试。
4. 抽查 diff：只增加请求上下文传递，不改日志消息和业务字段。

## 4. 出站与审计

- 公共 HTTP 客户端透传 `X-Request-ID`（调用方显式头优先）。
- 签名客户端确认签名不覆盖该头后透传；请求/响应日志用 context-aware 日志。
- 所有出站 HTTP/WS/RPC/SDK 客户端接入统一的请求/响应全量日志包装（记录 URL、参数、状态、响应体、耗时）。
- 审计 `trace_id` 复用请求 `request_id`；后台任务保持稳定业务 trace。

## 5. 验证

- 新增/补充测试（见 `references/acceptance-checklist.md`）。
- 实际发一次请求，检查：
  - 响应头 `X-Request-ID`
  - 访问日志与业务日志同一 `request_id`
  - 审计 `trace_id` 一致（项目有审计表时）
  - 下游收到的 `X-Request-ID`
- 确认脱敏：日志里敏感字段保留前后片段与 `******`，无完整凭据。

## 6. 文档与回滚

- 更新项目日志字段字典、运维排查文档、CHANGELOG。
- 回滚：日志与中间件改动无数据结构/协议变更，直接回退代码即可；如已发布，旧日志字段仍兼容。
