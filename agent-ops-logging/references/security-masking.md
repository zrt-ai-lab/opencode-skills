# 脱敏与日志安全

## 原则

1. **脱敏不是清空**：敏感字段保留可识别的前后片段，中间用固定 `******` 代替，字段名必须保留，方便按前后缀和字段名查询追踪。
2. **不落原文**：任何环境都不写 Cookie、Authorization、AK/SK、Token、密码、签名、Query Secret 的完整值。
3. **记录脱敏后的全量内容**：请求/响应 URL、query、参数、body 要记录以便排查，但敏感字段必须局部脱敏；不能因为含凭据就整段丢弃。
4. **超长截断**：单条日志有可配置字节上限（如 64KB），截断后追加 `...[truncated]` 并标记截断标志，保持 UTF-8 合法；二进制/流式/文件上传只记类型与大小占位。
5. **字段名可查**：保留 `authorization_masked`、`session_token_masked`、`query_secret_masked` 等字段名，不因脱敏而删除字段。

## 掩码规则

| 长度 | 保留 | 示例 |
|---|---|---|
| ≤ 2 | 全部替换为 `****` | `ab` → `****` |
| 3～6 | 前 1 后 1 | `abcde` → `a******e` |
| 7～15 | 前 2 后 2 | `abcdefgh` → `ab******gh` |
| ≥ 16 | 前 6 后 6 | `abcdefghijklmnop` → `abcdef******klmnop` |

API Key：保留前缀和 key_id 片段，例如 `sk_live_0123456789abcdef_******`。

## 需要掩码的字段

- Cookie：`session_token`、`secret_token`、`XSRF-TOKEN` 等
- 请求头：`Authorization`、`X-Query-Secret`、API Key、Bearer Token
- URL query：`password`、`passwd`、`pwd`、`authorization`，以及 key 包含 `token`、`secret`、`ticket`、`api_key`、`apikey`、`access_key`、`private_key` 的参数
- 请求/响应体中的密码、密钥、签名（如需记录，先局部掩码）
- 外部系统错误信息中的凭据片段（先清洗再记录）

## 禁止

- 把敏感字段整个替换为 `***`、`<redacted>`、`[hidden]` 或直接不输出字段
- 在日志里输出未脱敏的完整 URL（含 query 凭据）或未脱敏 body
- 在 panic/错误堆栈中输出请求原文
- 在测试输出中打印真实凭据

## 检查

- 脱敏单测：断言日志包含前后片段和 `******`，不包含完整原值。
- 访问日志中敏感字段只能以 `*_masked` 或局部掩码形式出现。
