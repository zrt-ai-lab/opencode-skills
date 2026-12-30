# <服务名> 运维日志字段字典

## 请求关联

| 字段 | 类型 | 说明 |
|---|---|---|
| `request_id` | string | 入口中间件生成的请求 ID，与响应头 `X-Request-ID` 一致 |
| `client_request_id` | string | 客户端传入的 `X-Request-ID`（如有） |
| `event` | string | 事件类型，访问日志固定 `http_access` |
| `request_started_at` | string | 请求开始时间（RFC3339Nano） |

## 访问日志

| 字段 | 说明 |
|---|---|
| `method` / `path` / `route` | HTTP 方法、实际路径、路由模板 |
| `raw_query` | 查询串（敏感参数已局部脱敏） |
| `status` | HTTP 状态码 |
| `latency_ms` | 耗时（毫秒） |
| `request_bytes` / `response_bytes` | 请求/响应大小 |
| `client_ip` / `remote_addr` / `host` / `protocol` | 来源与协议 |
| `user_agent` / `referer` / `origin` / `x_forwarded_for` | 来源信息 |
| `request_tenant_id` / `request_caller_id` / `request_owner_id` | 请求身份头（按项目实际字段名） |
| `actor_type` / `actor_id` / `actor_name` / `auth_source` | 访问主体 |
| `user_id` / `tenant_id` / `role` | 已鉴权用户（按项目实际字段名） |
| `business_success` / `business_code` / `business_message` | 统一响应业务结果 |
| `request_url` | 完整请求 URL（敏感 query 局部脱敏） |
| `request_body` | 请求体（JSON/表单/文本，局部脱敏，有界截断） |
| `response_body` | 响应体（局部脱敏，有界截断） |
| `errors` | 处理链错误 |

## 出站外部 API 日志（event=external_http_call）

| 字段 | 说明 |
|---|---|
| `external_system` / `client` | 外部系统标识 |
| `operation` | 业务动作 |
| `method` / `url` | HTTP 方法与完整 URL（query 脱敏） |
| `request_content_type` / `request_body` | 请求内容类型与请求体（脱敏、有界） |
| `status` / `response_content_type` / `response_body` | 响应状态与响应体（脱敏、有界） |
| `duration_ms` / `attempt` | 耗时与重试 |
| `success` / `err` | 结果与错误 |
| `request_id` | 内部关联 ID |
| `upstream_request_id` | 上游请求 ID |

## 业务日志公共字段

| 字段 | 说明 |
|---|---|
| `request_id` | 由 context-aware 日志方法自动带出（请求路径） |
| 业务实体 ID | 如 `user_id`、`tenant_id`、`order_id`、`resource_id` |
| `action` | 业务动作 |
| `result` | 结果（success/failed/skipped 等） |
| `err` | 错误信息（禁止只打 err） |
| `duration_ms` / `elapsed` | 耗时 |

## 审计

| 字段 | 说明 |
|---|---|
| `trace_id` | 用户写操作复用 `request_id`；后台任务使用稳定业务 trace |
| `action` / `step` | 操作与步骤 |
| `success` / `response_code` / `response_msg` | 结果 |

## 脱敏字段

| 原字段 | 日志字段 | 规则 |
|---|---|---|
| Cookie `session_token` | `session_token_masked` | 保留前后片段 + `******` |
| `Authorization` | `authorization_masked` | 同上；API Key 保留 `sk_<id>_******` |
| `X-Query-Secret` | `query_secret_masked` | 同上 |
| URL 敏感 query 参数 | `raw_query` 内 | 值局部掩码，key 保留 |
