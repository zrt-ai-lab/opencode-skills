# 访问日志样例（单行 JSON）

```json
{"level":"INFO","ts":"2026-12-29T10:00:00.000+0800","caller":"middleware/access_log.go:100","msg":"http request","event":"http_access","request_id":"0e7f0a3c-2d1e-4d2a-9c9f-6f5f6a7b8c9d","request_started_at":"2026-12-29T10:00:00.000+08:00","method":"POST","path":"/v1/orders/123/items","route":"/v1/orders/:id/items","request_url":"https://api.example.com/v1/orders/123/items","raw_query":"","status":200,"latency_ms":42,"request_bytes":128,"response_bytes":76,"client_ip":"10.0.0.1","remote_addr":"10.0.0.1:51234","host":"api.example.com","protocol":"HTTP/1.1","content_type":"application/json","origin":"https://api.example.com","x_forwarded_for":"10.0.0.1","user_agent":"Mozilla/5.0","referer":"https://api.example.com/orders/123","request_tenant_id":"tenant-1","request_caller_id":"caller-1","request_owner_id":"owner-1","session_token_masked":"OT-c84******c040","authorization_masked":"Bearer ab12******cd34","actor_type":"user","actor_id":"user-123","actor_name":"Alice","auth_source":"sso","user_id":"user-123","uid":"uid-123","business_success":true,"business_code":0,"business_message":"","request_body":"{\"item_id\":123,\"enabled\":true}","response_body":"{\"success\":true,\"code\":0}"}
```

## 同一请求的业务日志样例

```json
{"level":"WARN","ts":"2026-12-29T10:00:00.010+0800","caller":"service/order.go:88","msg":"order item toggle failed","request_id":"0e7f0a3c-2d1e-4d2a-9c9f-6f5f6a7b8c9d","user_id":"user-123","order_id":9329,"action":"order_item_toggle","err":"upstream timeout"}
```

## 查询

```bash
grep '"request_id":"0e7f0a3c-2d1e-4d2a-9c9f-6f5f6a7b8c9d"' logs/user-api/app.log | jq .
```
