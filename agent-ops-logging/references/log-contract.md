# 日志契约与字段字典

## 1. 请求关联 ID

| 项 | 约定 |
|---|---|
| 请求头 | `X-Request-ID`（响应头同名返回；入站/出站都使用） |
| 生成 | 入口中间件生成 UUID（或等价唯一 ID） |
| 上游传入 | 不覆盖内部 ID；单独记录 `client_request_id` |
| context | 中间件写入请求上下文，业务日志通过 context-aware 日志方法自动带出 |
| 审计 | 用户请求写操作审计的 `trace_id = request_id`（项目有审计记录时） |
| 后台任务 | 使用稳定业务 trace（任务 ID / 事件 ID / 订单号），不伪造请求 ID |

## 2. 访问日志（每请求一行）

必须字段：

| 字段 | 说明 |
|---|---|
| `event` | 固定 `http_access` |
| `request_id` | 内部请求 ID，与响应头一致 |
| `request_started_at` | 请求开始时间（ISO-8601/RFC3339） |
| `method` / `path` / `route` | HTTP 方法、实际路径、匹配路由模板 |
| `raw_query` | 查询串（敏感参数已局部脱敏） |
| `status` | HTTP 状态码 |
| `latency_ms` | 耗时毫秒 |
| `request_bytes` / `response_bytes` | 请求/响应大小 |
| `client_ip` / `remote_addr` / `host` / `protocol` | 来源与协议 |
| `user_agent` / `referer` / `origin` / `x_forwarded_for` | 来源信息（有长度上限） |
| `request_tenant_id` / `request_caller_id` / `request_owner_id` | 请求身份头（按项目实际字段名） |
| `actor_type` / `actor_id` / `actor_name` / `auth_source` | 访问主体 |
| `user_id` / `uid` / 企业 / 角色等 | 已鉴权用户（如有） |
| `business_success` / `business_code` / `business_message` | 统一响应结构的业务结果 |
| `request_url` | 完整请求 URL（敏感 query 已局部脱敏） |
| `request_body` | 请求体（JSON/表单/文本，局部脱敏后记录；二进制/流式只记占位） |
| `response_body` | 响应体（局部脱敏后记录，超限截断并标记 `response_body_truncated`） |
| `errors` | 处理链错误（如有） |

可选项：`client_request_id`、脱敏后的凭据字段（如 `authorization_masked`、`session_token_masked`）、`response_envelope_truncated`。

要求：
- 记录完整 URL、query、请求体和响应体，但敏感字段必须局部脱敏；单条日志有可配置字节上限（如 64KB），超限截断并标记。
- 访问日志中间件必须是第一个中间件，保证后续鉴权中间件能读到 `request_id`。

## 3. 业务日志

- 结构化键值：使用 context-aware 日志方法输出稳定键值（Go 示例：`logger.InfoCtx(ctx, "事件描述", "key", value, ...)`）。
- 事件名用简短英文/下划线，同一事件字段稳定，例如：
  - `cleanup round`：`scanned`、`deleted`、`failed`
  - `external http error`：`client`、`method`、`url`、`elapsed`、`attempt`、`err`
- 必带定位字段：业务实体 ID（如 `user_id`、`tenant_id`、`order_id`、`resource_id`）、`action`、`result`、`err`。
- 错误日志：带业务码/上游 `request_id`/失败步骤，禁止只打 `err`。
- 级别：
  - Info：关键业务节点、完成、数量统计
  - Warn：可恢复、降级、重试、锁竞争、回退
  - Error：需要人工关注的失败
  - Debug：仅开发/排障，不用于生产关键路径
- 高频循环日志：按批汇总或采样，禁止每条记录都打一行。
- 异步任务/协程：从父上下文派生并传递；后台任务不要强带请求 `request_id`。

## 4. 审计日志

- 用户写操作：`trace_id` 复用请求 `request_id`，记录操作人、租户/组织、角色、IP、UA、HTTP 方法/路径、耗时、成功/失败、业务码。
- 多步操作：同一 trace_id 串联，每步记录 step 与累计耗时。
- 后台任务：稳定业务 trace，并记录实际执行主体（`role=system`、operator）。
- 失败也要落审计（旁路落库，不影响主业务）。

## 5. 出站 HTTP 外部 API 调用（必须具备）

所有出站 HTTP 请求（包括签名客户端、SDK、直连客户端）必须输出统一的外部调用日志：

| 字段 | 说明 |
|---|---|
| `event` | 固定 `external_http_call` |
| `external_system` / `client` | 外部系统标识（payment-gateway、sms-provider 等） |
| `operation` | 业务动作（如 GetQuota、CreateOrder） |
| `method` / `url` | HTTP 方法与完整 URL（query 已局部脱敏） |
| `request_content_type` / `request_body` | 请求参数/请求体（局部脱敏，超限截断） |
| `status` / `response_content_type` / `response_body` | 响应状态与响应体（局部脱敏，超限截断） |
| `duration_ms` / `attempt` | 耗时与重试次数 |
| `success` / `err` | 结果与错误（含上游业务码） |
| `request_id` | 来自 context 的内部关联 ID |
| `upstream_request_id` | 外部系统返回/生成的请求 ID（不要占用 `request_id`） |

要求：
- 公共 HTTP 客户端：若调用方未显式设置 `X-Request-ID`，且 ctx 中有 `request_id`，自动写入请求头。
- 请求/响应体记录后必须完整回放给业务调用方，不能改变业务流程。
- 二进制、文件上传、SSE 等不适合记录的响应只记类型/大小占位。
- 签名客户端：确认签名覆盖范围不包含 `X-Request-ID`；包含时需评估或跳过透传。

## 6. 非 HTTP 外部调用（WebSocket / RPC / SDK）

HTTP 之外的统一封装调用也输出同结构日志，`event` 使用 `external_rpc_call`：
`external_system`、`operation`/`method`、`endpoint`（URL/网关地址）、`request_body`（参数，脱敏）、`response_body`（响应，脱敏）、`duration_ms`、`success`、`err`、`request_id`、`upstream_request_id`（如 RPC/调用 ID）。第三方 SDK 在客户端包装层记录，不在每个业务调用点重复实现。

## 7. 查询示例

```bash
# 按请求 ID 查访问日志、业务日志和外部调用日志
jq -c 'select(.request_id=="<id>")' logs/<service>/app.log

# 看一次请求的全部访问日志
grep '"request_id":"<id>"' logs/<service>/app.log | jq .

# 按业务 ID + 时间窗
jq -c 'select(.user_id=="u1" and .ts>="2026-12-29T10:00:00")' logs/<service>/app.log
```
