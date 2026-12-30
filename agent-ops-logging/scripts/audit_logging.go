// 扫描 Go 项目日志调用，评估 agent 可读运维日志改造量。
//
// 用法：go run scripts/audit_logging.go /path/to/repo
package main

import (
	"fmt"
	"go/ast"
	"go/parser"
	"go/token"
	"os"
	"path/filepath"
	"strings"
)

var sensitiveMarkers = []string{"cookie", "authorization", "token", "secret", "password", "passwd", "api_key", "apikey", "ticket"}

type stats struct {
	files           int
	total           int
	ctxAware        int
	inCtxFunc       int
	inCtxMigratable int
	sprintfCalls    int
	sensitiveFields int
	sensitiveByName map[string]int
}

func main() {
	if len(os.Args) < 2 {
		fmt.Fprintln(os.Stderr, "usage: go run scripts/audit_logging.go <repo>")
		os.Exit(2)
	}
	root := os.Args[1]
	st := &stats{sensitiveByName: map[string]int{}}
	fset := token.NewFileSet()
	err := filepath.Walk(root, func(path string, info os.FileInfo, err error) error {
		if err != nil {
			return nil
		}
		if info.IsDir() {
			base := info.Name()
			if base == ".git" || base == "vendor" || base == "node_modules" || base == ".ai-harness" {
				return filepath.SkipDir
			}
			return nil
		}
		if !strings.HasSuffix(path, ".go") || strings.HasSuffix(path, "_test.go") {
			return nil
		}
		f, err := parser.ParseFile(fset, path, nil, 0)
		if err != nil {
			return nil
		}
		if !importsLogger(f) {
			return nil
		}
		st.files++
		ast.Inspect(f, func(n ast.Node) bool {
			fd, ok := n.(*ast.FuncDecl)
			if !ok || fd.Body == nil {
				return true
			}
			ctxNames := ctxParamNames(fd)
			hasCtx := len(ctxNames) > 0
			ast.Inspect(fd.Body, func(m ast.Node) bool {
				ce, ok := m.(*ast.CallExpr)
				if !ok {
					return true
				}
				sel, ok := ce.Fun.(*ast.SelectorExpr)
				if !ok {
					return true
				}
				id, ok := sel.X.(*ast.Ident)
				if !ok || id.Name != "logger" {
					return true
				}
				name := sel.Sel.Name
				isPlain := name == "Info" || name == "Warn" || name == "Error" || name == "Debug" || name == "Fatal"
				isCtx := name == "InfoCtx" || name == "WarnCtx" || name == "ErrorCtx" || name == "DebugCtx" || name == "FatalCtx"
				if !isPlain && !isCtx {
					return true
				}
				st.total++
				if isCtx {
					st.ctxAware++
				}
				if hasCtx {
					st.inCtxFunc++
					if isPlain {
						st.inCtxMigratable++
					}
				}
				if len(ce.Args) > 0 {
					if call, ok := ce.Args[0].(*ast.CallExpr); ok {
						if se, ok := call.Fun.(*ast.SelectorExpr); ok {
							if x, ok := se.X.(*ast.Ident); ok && x.Name == "fmt" && se.Sel.Name == "Sprintf" {
								st.sprintfCalls++
							}
						}
					}
				}
				start := 1 // Info(msg, kv...)
				if isCtx {
					start = 2 // InfoCtx(ctx, msg, kv...)
				}
				for i := start; i+1 < len(ce.Args); i += 2 {
					lit, ok := ce.Args[i].(*ast.BasicLit)
					if !ok || lit.Kind != token.STRING {
						continue
					}
					key := strings.ToLower(strings.Trim(lit.Value, `"`))
					if isSensitiveKey(key) {
						st.sensitiveFields++
						st.sensitiveByName[key]++
					}
				}
				return true
			})
			return false
		})
		return nil
	})
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	fmt.Printf("files_with_logger=%d\n", st.files)
	fmt.Printf("logger_calls_total=%d\n", st.total)
	fmt.Printf("ctx_aware_calls=%d\n", st.ctxAware)
	fmt.Printf("plain_calls_in_ctx_funcs=%d (可迁移到 *Ctx)\n", st.inCtxMigratable)
	fmt.Printf("logger_first_arg_fmt_sprintf=%d\n", st.sprintfCalls)
	fmt.Printf("sensitive_key_fields=%d\n", st.sensitiveFields)
	for k, v := range st.sensitiveByName {
		fmt.Printf("  sensitive_key %s: %d\n", k, v)
	}
	fmt.Println("\n提示：plain_calls_in_ctx_funcs 只是可迁移估算；迁移需排除 ctx 遮蔽、_ 形参及后台 goroutine。敏感字段请确认是否已局部脱敏（保留前后片段 + ******）。")
}

func isSensitiveKey(key string) bool {
	if key == "ak" || key == "sk" || strings.HasSuffix(key, "_ak") || strings.HasSuffix(key, "_sk") {
		return true
	}
	for _, marker := range sensitiveMarkers {
		if strings.Contains(key, marker) {
			return true
		}
	}
	return false
}

func importsLogger(f *ast.File) bool {
	for _, imp := range f.Imports {
		if strings.HasSuffix(strings.Trim(imp.Path.Value, `"`), "/logger") || strings.Trim(imp.Path.Value, `"`) == "logger" {
			return true
		}
	}
	return false
}

func ctxParamNames(fd *ast.FuncDecl) map[string]bool {
	out := map[string]bool{}
	if fd.Type.Params == nil {
		return out
	}
	for _, field := range fd.Type.Params.List {
		sel, ok := field.Type.(*ast.SelectorExpr)
		if !ok {
			continue
		}
		id, ok := sel.X.(*ast.Ident)
		if !ok || sel.Sel.Name != "Context" || id.Name != "context" {
			continue
		}
		for _, name := range field.Names {
			if name.Name != "_" {
				out[name.Name] = true
			}
		}
	}
	return out
}
