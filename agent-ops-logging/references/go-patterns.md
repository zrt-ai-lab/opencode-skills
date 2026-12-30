# Go / Gin / zap 参考实现（仅 Go 项目使用）

仅当项目是 Go 时使用本文件；其他语言看 [language-examples.md](language-examples.md) 或按同样模式实现。包名、日志库、请求头、目录结构按项目实际替换。

## 1. logger 的 context 支持

```go
package logger

import "context"

type requestIDKey struct{}

const RequestIDHeader = "X-Request-ID"

func WithRequestID(ctx context.Context, requestID string) context.Context {
	if ctx == nil {
		ctx = context.Background()
	}
	if requestID == "" {
		return ctx
	}
	return context.WithValue(ctx, requestIDKey{}, requestID)
}

func RequestID(ctx context.Context) string {
	if ctx == nil {
		return ""
	}
	if v, ok := ctx.Value(requestIDKey{}).(string); ok {
		return v
	}
	return ""
}

func WithRequestIDFields(ctx context.Context, kv ...interface{}) []interface{} {
	id := RequestID(ctx)
	if id == "" {
		return kv
	}
	out := make([]interface{}, 0, len(kv)+2)
	out = append(out, "request_id", id)
	out = append(out, kv...)
	return out
}

func InfoCtx(ctx context.Context, msg string, kv ...interface{})  { L().Infow(msg, WithRequestIDFields(ctx, kv...)...) }
func WarnCtx(ctx context.Context, msg string, kv ...interface{})  { L().Warnw(msg, WithRequestIDFields(ctx, kv...)...) }
func ErrorCtx(ctx context.Context, msg string, kv ...interface{}) { L().Errorw(msg, WithRequestIDFields(ctx, kv...)...) }
func DebugCtx(ctx context.Context, msg string, kv ...interface{}) { L().Debugw(msg, WithRequestIDFields(ctx, kv...)...) }
func FatalCtx(ctx context.Context, msg string, kv ...interface{}) { L().Fatalw(msg, WithRequestIDFields(ctx, kv...)...) }
```

## 2. 访问日志中间件

```go
func AccessLog() gin.HandlerFunc {
	return func(c *gin.Context) {
		startedAt := time.Now()
		requestID := uuid.NewString()
		clientRequestID := strings.TrimSpace(c.GetHeader("X-Request-ID"))
		c.Set(requestIDKey, requestID)
		c.Header("X-Request-ID", requestID)
		if c.Request != nil {
			c.Request = c.Request.WithContext(logger.WithRequestID(c.Request.Context(), requestID))
		}
		capture := &responseEnvelopeWriter{ResponseWriter: c.Writer}
		c.Writer = capture
		c.Next()
		fields := []interface{}{
			"event", "http_access",
			"request_id", requestID,
			"method", c.Request.Method,
			"path", c.Request.URL.Path,
			"route", c.FullPath(),
			"status", c.Writer.Status(),
			"latency_ms", time.Since(startedAt).Milliseconds(),
		}
		if clientRequestID != "" {
			fields = append(fields, "client_request_id", clientRequestID)
		}
		if success, code, message, ok := capture.envelope(); ok {
			fields = append(fields, "business_success", success, "business_code", code, "business_message", message)
		}
		logger.Info("http request", fields...)
	}
}
```

要点：
- 注册顺序：`r.Use(AccessLog(), Recovery())`，保证鉴权中间件能取到 `request_id`。
- 响应信封解析限制大小（如 64KB），超限标记截断。
- 凭据字段只写脱敏后的字段，不写原文。

## 3. 业务日志迁移

目标：

```go
// 之前
logger.Info("order create failed", "user", userID, "err", err)
// 之后
logger.InfoCtx(ctx, "order create failed", "user", userID, "err", err)
```

批量迁移注意事项：
- 只迁移函数参数里直接有 `ctx context.Context` 的调用（或明显派生 ctx）；后台 goroutine、纯工具函数保持不变。
- 跳过函数体内存在同名 `ctx` 遮蔽的情况。
- 跳过形参名为 `_` 的情况（`_ context.Context`），改用函数内实际 ctx 或保持原调用。
- 迁移后必须 `gofmt`、`go build ./...`、`go vet ./...` 和受影响包测试。
- 不要改变日志消息文案和既有字段顺序。

## 4. 出站全量日志 Transport（推荐统一实现）

所有出站 HTTP 客户端共用同一个 Transport，自动记录外部 API 的 method/url/请求体/状态/响应体：

```go
type loggingTransport struct {
	base         http.RoundTripper
	maxBodyBytes int
}

func NewLoggingTransport(base http.RoundTripper) http.RoundTripper {
	if base == nil {
		base = http.DefaultTransport
	}
	if _, ok := base.(*loggingTransport); ok {
		return base
	}
	return &loggingTransport{base: base, maxBodyBytes: 16 << 10}
}

func (t *loggingTransport) RoundTrip(req *http.Request) (*http.Response, error) {
	ctx := req.Context()
	if req.Header.Get(logger.RequestIDHeader) == "" {
		if id := logger.RequestID(ctx); id != "" {
			req.Header.Set(logger.RequestIDHeader, id)
		}
	}
	// 请求体：TeeReader 采集有界副本，原样发送
	// 响应体：读有界前缀后重拼 resp.Body，保证调用方读到完整内容
	// 日志字段：event=external_http_call, method, url(脱敏), request_body, status,
	// response_body, duration_ms, success, err；敏感 context 只记 redacted 标记
}
```

接入方式：所有 `&http.Client{...}` 设置 `Transport: httputil.NewLoggingTransport(nil)`；已有自定义 Transport 时包一层 `NewLoggingTransport(custom)`；测试注入的 client 也要 wrap 其 Transport，避免漏采。

## 5. 入站请求/响应体日志

访问日志中间件在 handler 前用 TeeReader 采集请求体、handler 后读取响应捕获缓冲；两者都用统一的 `MaskBody(contentType, body, maxBytes)` 脱敏后写入 `request_body` / `response_body`，并保留 `request_url`。响应体只用于日志，仍原样返回调用方。

## 6. 出站透传

公共 HTTP 客户端：

```go
for k, v := range req.Headers {
	httpReq.Header.Set(k, v)
}
if httpReq.Header.Get(logger.RequestIDHeader) == "" {
	if requestID := logger.RequestID(ctx); requestID != "" {
		httpReq.Header.Set(logger.RequestIDHeader, requestID)
	}
}
```

签名客户端：确认签名只覆盖固定头（如 `x-sign-*`、`Accept`、`Content-MD5`、`Date` 等），再在签名前后补充 `X-Request-ID` 头，不影响签名结果。签名日志改用 `logger.InfoCtx(ctx, ...)`。

## 7. 脱敏函数（保留前后片段）

```go
func maskCredential(value string) string {
	value = strings.TrimSpace(value)
	if value == "" {
		return ""
	}
	if len(value) <= 2 {
		return "****"
	}
	front, back := 1, 1
	if len(value) >= 7 {
		front, back = 2, 2
	}
	if len(value) >= 16 {
		front, back = 6, 6
	}
	return value[:front] + "******" + value[len(value)-back:]
}
```

URL query 敏感参数：解析 query 后对敏感 key 的值调用同一掩码函数，再重新编码；不要丢弃参数名。
请求/响应体：JSON 递归遍历对象，对敏感 key（token/secret/password/authorization/cookie 等）的值调用同一掩码函数；表单按参数名掩码；文本按 key=value 模式掩码；二进制/流式只记类型和大小；最后按字节/字符上限截断。

## 8. 测试模式

- logger：`WithRequestID` / `RequestID` 往返、空值不覆盖、`InfoCtx` 写入文件包含 `"request_id":"..."`、后台日志不带该字段。
- 中间件：handler 内断言 `c.Writer.Header().Get("X-Request-ID")`、`logger.RequestID(c.Request.Context())` 与访问日志 `request_id` 三者一致。
- 出站：httptest 服务端断言收到 `X-Request-ID`，且调用方显式头优先。
- 脱敏：断言日志包含前后片段和 `******`，不包含完整密钥；入站/出站请求与响应体都验证脱敏后落日志且原样返回调用方。
