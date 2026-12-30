# 多语言实现示例

字段契约与语言无关。下面只演示“请求 ID 注入 + context 日志 + 出站 HTTP 包装”的骨架，按项目技术栈替换。

## Node.js（Express / Fastify + pino）

```js
// middleware: 注入 request_id
app.use((req, res, next) => {
  const requestId = req.headers['x-request-id'] || crypto.randomUUID();
  res.setHeader('X-Request-ID', requestId);
  // 使用 AsyncLocalStorage 或把 requestId 挂到 req.log
  req.log = logger.child({ request_id: requestId });
  next();
});

// 出站 HTTP：包装 fetch/axios/undici
async function loggedFetch(url, options = {}) {
  const requestId = currentRequestId();
  const headers = { ...(options.headers || {}) };
  if (requestId) headers['X-Request-ID'] = requestId;
  const started = Date.now();
  const response = await fetch(url, { ...options, headers });
  const body = await response.clone().text();
  logger.info({
    event: 'external_http_call',
    request_id: requestId,
    method: options.method || 'GET',
    url: maskUrl(url),
    request_content_type: headers['Content-Type'],
    request_body: maskBody(options.body),
    status: response.status,
    response_content_type: response.headers.get('content-type'),
    response_body: maskBody(body),
    duration_ms: Date.now() - started,
    success: response.ok,
  }, 'external http call');
  return response;
}
```

## Python（FastAPI / Flask + logging/structlog）

```python
import contextvars, uuid, time, httpx

request_id_var = contextvars.ContextVar("request_id", default="")

@app.middleware("http")
async def access_log(request, call_next):
    request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
    request_id_var.set(request_id)
    started = time.time()
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    logger.info("http_access", extra={
        "event": "http_access", "request_id": request_id,
        "method": request.method, "path": request.url.path,
        "status": response.status_code, "latency_ms": int((time.time()-started)*1000),
    })
    return response

async def logged_request(method, url, **kwargs):
    request_id = request_id_var.get()
    headers = {**kwargs.pop("headers", {})}
    if request_id:
        headers["X-Request-ID"] = request_id
    started = time.time()
    async with httpx.AsyncClient() as client:
        response = await client.request(method, url, headers=headers, **kwargs)
    logger.info("external_http_call", extra={
        "event": "external_http_call", "request_id": request_id,
        "method": method, "url": mask_url(url),
        "request_body": mask_body(kwargs.get("json") or kwargs.get("data")),
        "status": response.status_code, "response_body": mask_body(response.text),
        "duration_ms": int((time.time() - started) * 1000),
        "success": 200 <= response.status_code < 400,
    })
    return response
```

## Java（Spring Boot + MDC + RestTemplate/WebClient）

```java
// Filter: 注入 request_id 到 MDC
public class RequestIdFilter extends OncePerRequestFilter {
  protected void doFilterInternal(HttpServletRequest req, HttpServletResponse res, FilterChain chain) {
    String requestId = Optional.ofNullable(req.getHeader("X-Request-ID"))
        .filter(s -> !s.isBlank()).orElse(UUID.randomUUID().toString());
    MDC.put("request_id", requestId);
    res.setHeader("X-Request-ID", requestId);
    try { chain.doFilter(req, res); } finally { MDC.remove("request_id"); }
  }
}

// 出站：ClientHttpRequestInterceptor / ExchangeFilterFunction
public class LoggingInterceptor implements ClientHttpRequestInterceptor {
  public ClientHttpResponse intercept(HttpRequest request, byte[] body, ClientHttpRequestExecution ex) throws IOException {
    String requestId = MDC.get("request_id");
    if (requestId != null) request.getHeaders().set("X-Request-ID", requestId);
    long start = System.currentTimeMillis();
    ClientHttpResponse response = ex.execute(request, body);
    byte[] responseBody = response.getBody().readAllBytes();
    log.info("external_http_call method={} url={} request_content_type={} request_body={} status={} response_content_type={} response_body={} duration_ms={} request_id={}",
        request.getMethod(), maskUrl(request.getURI()), request.getHeaders().getContentType(), maskBody(body),
        response.getStatusCode(), response.getHeaders().getContentType(), maskBody(responseBody),
        System.currentTimeMillis() - start, requestId);
    // 注意：getBody() 只能读取一次，需用可重复读取的响应包装或缓存后回放给调用方。
    return response;
  }
}
```

## 通用要求

- 日志库必须支持结构化字段（JSON/键值），不要拼接字符串。
- 请求 ID 通过语言内置的上下文机制传递：Go `context.Context`、Node `AsyncLocalStorage`、Python `contextvars`、Java `MDC`。
- 出站 HTTP 统一在客户端/拦截器层记录，避免每个业务调用点重复实现。
- 脱敏逻辑放在公共工具层，所有入站/出站日志复用同一套规则。
