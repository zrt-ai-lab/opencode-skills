---
name: agent-ops-logging
description: 为任意后端服务接入或完善 agent 可读的运维日志：自动识别语言与技术栈，用 request_id 串联入站 API、业务日志、审计和出站外部 API 调用（记录完整 URL、参数、响应），定义结构化字段契约、局部脱敏（保留前后片段 + ******）、日志落盘轮转与验收测试。当用户要求给服务加日志、完善后端日志、让 agent 能查请求全链路、加 request_id、记录外部 API 调用、日志可观测或运维日志改造时使用本技能。
metadata:
  author: zhairuitao
  version: "1.0.0"
  language: zh-CN
compatibility: 需要项目源码可读
---

# Agent 可读运维日志接入

目标：让 agent 和运维人员只看日志就能回答——**哪个请求、谁发起、做了什么、调用到哪、结果如何、错在哪、关联了哪些写操作**。

本技能适用于任意后端服务，不绑定语言、框架、日志库或具体业务；[go-patterns.md](references/go-patterns.md) 只提供 Go/Gin/zap 的一种参考实现，其他语言按同一字段契约实现即可。

## 先自动识别技术栈（第一步，不得假设语言）

进入项目后先按仓库文件判断语言/框架/日志栈，再选用对应参考实现；所有语言遵循同一份字段契约：

| 语言/栈 | 识别信号 | 常见日志/上下文机制 |
|---|---|---|
| Go | `go.mod`、`*.go` | zap/logrus/slog、`context.Context`、`http.RoundTripper` |
| Node.js | `package.json`、`*.ts/*.js` | pino/winston、`AsyncLocalStorage`、axios/fetch/undici 拦截器 |
| Python | `pyproject.toml`/`requirements.txt`、`*.py` | structlog/logging、`contextvars`、httpx/requests 钩子 |
| Java/Kotlin | `pom.xml`/`build.gradle`、`*.java` | logback/log4j2、MDC、Spring `ClientHttpRequestInterceptor`/WebFilter |
| .NET | `*.csproj`、`*.cs` | Serilog/ILogger、`Activity`/`AsyncLocal`、`DelegatingHandler` |
| PHP | `composer.json`、`*.php` | Monolog、Guzzle middleware |
| Rust | `Cargo.toml`、`*.rs` | tracing、tower middleware |
| 其他 | 按项目实际 | 只要支持结构化日志 + 请求上下文传递即可 |

- 语言只影响“怎么拿到 context、怎么包 HTTP 客户端”，不影响字段契约、脱敏规则、关联 ID 设计和验收标准。
- 参考实现：Go 见 [go-patterns.md](references/go-patterns.md)；Node/Python/Java 见 [language-examples.md](references/language-examples.md)；其他语言按同样模式实现。
- `scripts/audit_logging.go` 只是 Go 项目的可选扫描工具，其他语言用 grep/rg/AST 工具统计同等指标（日志调用数、可加 request_id 的调用、字符串拼接、敏感字段）。

## 核心原则

1. **一个请求一个 ID**：入口中间件为每个请求生成内部 `request_id`（上游传入的 `X-Request-ID` 另记 `client_request_id`，不覆盖内部 ID），写入请求 context，响应头回 `X-Request-ID`。
2. **所有日志带同一个 ID**：业务日志通过 context-aware 日志方法（Go：`*Ctx(ctx, ...)`；Node：child logger/AsyncLocalStorage；Python：contextvars；Java：MDC 等）自动输出 `request_id`；审计 `trace_id = request_id`（如有审计）；出站 HTTP/WS/RPC 透传 `X-Request-ID`。
3. **单行 JSON，字段稳定**：一条日志一行 JSON，字段名固定、可被 grep/jq/程序解析；不要用字符串拼接整句。
4. **全链路可查**：入站 API 记录完整 URL/query/请求体/响应状态与响应体；出站外部 API 统一记录 external_system、method、完整 URL/query、请求参数/请求体、响应状态、响应体、耗时和重试；全部通过同一个 `request_id` 串联。`request_id` 只表示本服务内部关联 ID，上游调用 ID 记 `upstream_request_id`。
5. **脱敏保留可查片段**：敏感字段不能整段清空或删字段，保留前后片段，中间用 `******` 代替（规则见 [security-masking.md](references/security-masking.md)）。请求/响应体记录脱敏后的内容，按可配置字节上限截断并带截断标记。
6. **日志可定位**：错误日志必须带业务 ID、业务码、上游 request_id 等可定位字段；关键业务节点打 Info，降级/重试打 Warn，失败打 Error。
7. **日志可落盘可查询**：按服务隔离日志文件/流，按天或大小轮转并保留固定天数；启动期 stdout/stderr 单独保留。具体目录、格式和采集方式按项目约定。

## 语言无关的实现骨架

1. **入口中间件**：生成/读取 `request_id`，写入请求 context 和响应头。
2. **日志封装**：提供 context-aware 日志方法（按语言分别用 context/child logger/contextvars/MDC 等），自动输出 `request_id`；后台任务使用稳定业务 trace。
3. **入站日志**：在中间件记录 method/path/route/URL/query/请求体/状态/响应体/耗时/主体/业务结果。
4. **出站日志**：统一包装 HTTP 客户端/拦截器/Transport，以及 WS/RPC/SDK 客户端，记录每个外部 API 的 method/URL/请求参数/状态/响应体/耗时。
5. **脱敏与截断**：统一函数处理凭据、URL query、JSON/表单/文本 body，保留前后片段 + `******`，超限截断。
6. **测试与验收**：覆盖 context 注入、日志字段、脱敏、出站透传、敏感 body 不落原文。

## 执行流程

1. **识别技术栈与盘点现状**
   - 先按仓库文件自动识别语言/框架/日志栈（见上表），再识别现有 logger、访问日志中间件、日志输出位置/轮转、脱敏逻辑、HTTP/WS/RPC 客户端封装。
   - 用该语言适用的扫描方式统计：日志调用总量、可用请求上下文包装的调用、字符串拼接式日志、敏感字段直接输出。Go 项目可选 `go run scripts/audit_logging.go <repo>`。
2. **定义契约**
   - 确定请求头名（默认 `X-Request-ID`）、context 存取方式、字段字典（参考 [templates/field-dictionary.md](templates/field-dictionary.md)）、事件命名、截断上限和掩码规则，写入项目文档。
3. **接入框架层（入站全量日志）**
   - 访问日志中间件：生成内部 `request_id` / 记录 `client_request_id` → 写 context → 响应头 `X-Request-ID` → 记录访问日志全部字段：`request_url`、`request_body`、`response_body`（均局部脱敏 + 有界截断）、状态、耗时、主体、业务结果；响应体原样返回调用方。
   - 日志封装：增加 request_id 存取与 context-aware 日志方法（命名按语言/项目约定，见对应参考实现），后台任务使用稳定业务 trace。
4. **迁移业务日志**
   - 把请求路径业务日志改为 context-aware 日志（Go：`*Ctx(ctx, ...)`；Node：child logger/AsyncLocalStorage；Python：contextvars；Java：MDC 等）。
   - 注意变量遮蔽、匿名函数/异步任务/后台任务不要强塞请求 ID。
   - 迁移后运行该项目的格式检查、静态检查、构建和受影响测试。
5. **出站透传与审计**
   - 公共 HTTP 客户端/签名客户端在 `X-Request-ID` 未显式设置时从 context 取值写入请求头；确认签名不覆盖该头。
   - 所有出站调用接入统一的请求/响应日志包装（HTTP：Go Transport、Node interceptor、Python httpx 事件钩子、Java Filter/Interceptor、.NET DelegatingHandler；WebSocket/RPC/SDK：调用层统一封装），记录外部 API 全量 URL/参数/响应字段。
   - 用户写操作审计的 `trace_id` 复用请求 `request_id`；后台任务用稳定业务 trace（如任务 ID / 事件 ID）。
6. **验证**
   - 补测试：请求上下文存取、context-aware 日志落盘字段、中间件 header/context/访问日志三者一致、出站头透传、出站全量日志回放不改业务、脱敏前后片段。
   - 跑项目对应的格式检查、静态检查、构建与测试，输出日志样例与按 `request_id` 的查询方法。
7. **文档**
   - 更新日志字段字典、排查手册和 CHANGELOG；说明新增字段、查询示例和回滚方式。

## 验收清单

- [ ] 任意 HTTP 响应带 `X-Request-ID`，与访问日志 `request_id` 一致
- [ ] 请求 context 带同一个 `request_id`
- [ ] 业务日志通过 context-aware 日志方法自动带 `request_id`
- [ ] 写操作审计 `trace_id` 与请求 `request_id` 一致
- [ ] 出站请求透传 `X-Request-ID`
- [ ] 入站访问日志包含 request_url、request_body、response_body（脱敏、有界）
- [ ] 每个外部 API 调用都有 external_http_call（HTTP）/ external_rpc_call（WS/RPC/SDK）日志，包含 method/url（或端点）、request_body、status、response_body、duration_ms
- [ ] `request_id` 只用于内部关联，上游 ID 记 `upstream_request_id`
- [ ] 敏感字段保留前后片段 + `******`，字段名不丢，超长截断
- [ ] JSON 单行、每服务独立文件、轮转与保留天数明确
- [ ] 单测覆盖中间件注入/日志字段/脱敏/出站透传/出站日志回放不改业务
- [ ] 文档含字段字典与按 `request_id` 查询示例

## 参考

- [日志契约与字段字典](references/log-contract.md)
- [Go / Gin / zap 参考实现](references/go-patterns.md)
- [多语言实现示例（Node/Python/Java）](references/language-examples.md)
- [存量项目迁移手册](references/migration-playbook.md)
- [脱敏与日志安全](references/security-masking.md)
- [验收清单](references/acceptance-checklist.md)
- 模板：[field-dictionary.md](templates/field-dictionary.md)、[access-log.md](templates/access-log.md)
- 扫描脚本（仅 Go 可选）：`go run scripts/audit_logging.go <repo>`
