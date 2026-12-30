# 验收清单

## 功能

- [ ] 入口中间件为每个请求生成 `request_id`，响应头 `X-Request-ID` 返回同一个值
- [ ] 客户端传入的 `X-Request-ID` 作为 `client_request_id` 记录（不覆盖内部 ID）
- [ ] 请求 context 中可取出同一个 `request_id`
- [ ] 业务日志通过 context-aware 日志方法自动带 `request_id`；无请求上下文的后台日志不带
- [ ] 用户写操作审计 `trace_id` 与请求 `request_id` 一致
- [ ] 出站 HTTP 请求透传 `X-Request-ID`（调用方显式设置优先）
- [ ] 签名客户端透传不影响签名结果
- [ ] 入站访问日志包含 request_url、request_body、response_body（脱敏、有界）
- [ ] 出站外部 API 日志包含 external_system/method/url（或端点）/request_body/status/response_body/duration_ms（WS/RPC 用 external_rpc_call）
- [ ] 外部调用日志有 `request_id`（内部）与 `upstream_request_id`（上游）区分

## 日志内容

- [ ] 访问日志包含 `event=http_access`、`request_id`、method/path/route、status、latency_ms、actor、business 结果
- [ ] 业务日志字段为稳定键值，无字符串拼接整句
- [ ] 错误日志包含业务 ID、业务码或上游 `request_id`
- [ ] 日志单行 JSON，可直接 `jq`/`grep`
- [ ] 每服务独立日志文件，轮转与保留天数明确

## 安全

- [ ] 敏感字段保留前后片段 + `******`，字段名保留
- [ ] 无完整 Cookie/Authorization/Token/AK-SK/密码/签名
- [ ] 入站与出站请求/响应体已按敏感 key 局部脱敏后再记录，敏感值保留前后片段 + `******`
- [ ] 出站请求/响应体读取后完整回放，不改变业务调用方拿到的内容
- [ ] 超长值截断并带 `[truncated]`，二进制/流式只记占位
- [ ] 脱敏单测通过

## 测试与验证

- [ ] 请求上下文存取测试
- [ ] context-aware 日志落盘 `request_id` 字段测试
- [ ] 入口中间件 header/context/访问日志 request_id 一致测试
- [ ] 出站 `X-Request-ID` 透传测试
- [ ] 脱敏测试
- [ ] 项目对应的格式检查、静态检查、构建通过
- [ ] 受影响测试通过
- [ ] 文档包含字段字典和按 `request_id` 查询示例
