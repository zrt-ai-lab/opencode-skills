# zlab-writer

ZLab 定制中文写作与质检 Skill。它面向技术文章、公众号、书稿和朋友圈，不模仿具体作者，也不靠堆禁词制造“活人感”。

## 设计目标

- 中文自然：句子先交代人和动作，长短有变化。
- 观点鲜明：直接给判断，证据和边界紧跟在旁边。
- 非流水账：每段必须带来新事实、动作、区别、例子或后果。
- 少 AI 味：识别模板化动作，而不只检查固定字符串。
- 事实可靠：现实、虚构和混合写作使用不同边界。
- 场景可切换：同一套底层规则适配技术稿、公众号、书稿和朋友圈。

## 安装

把整个 `zlab-writer` 目录复制到 Agent 的 Skills 目录，例如：

```bash
cp -r zlab-writer ~/.agents/skills/
```

## 使用方式

直接使用默认配置：

```text
使用 zlab-writer，把这份技术调研写成公众号文章。中文自然，观点明确，不编亲历。
```

明确指定模式和开关：

```text
使用 zlab-writer：mode=wechat，truth=factual，opinion=sharp，density=standard，personal_voice=verified，analogy=light。把这份材料写成公众号文章。
```

```text
使用 zlab-writer：mode=book，truth=hybrid，opinion=restrained。重写这一章，保留真实时间线，允许在已标注的故事段落里补场景。
```

```text
使用 zlab-writer：mode=moments，truth=factual，density=compact。写一条朋友圈，只保留一件事和一个判断。
```

### 支持的开关

| 轴 | 可选值 | 作用 |
|---|---|---|
| `mode` | `technical` / `wechat` / `book` / `moments` / `general` | 选择载体与结构 |
| `truth` | `factual` / `fiction` / `hybrid` | 决定事实与虚构边界 |
| `opinion` | `sharp` / `restrained` | 控制判断力度，不改变证据要求 |
| `density` | `compact` / `standard` / `deep` | 控制背景与例子展开程度 |
| `personal_voice` | `verified` / `off` / `fictional` | 控制第一人称来源 |
| `analogy` | `off` / `light` | 控制类比使用量；类比始终不能替代定义 |

## 本地质检

脚本只依赖 Python 标准库，支持 Markdown、HTML 和纯文本。

```bash
python3 scripts/lint_article.py --mode technical --truth factual article.md
python3 scripts/lint_article.py --strict --mode wechat article.html
python3 scripts/lint_article.py --mode book --truth fiction chapter.md
python3 scripts/lint_article.py --strict --mode moments post.txt
```

其他用法：

```bash
# JSON 输出
python3 scripts/lint_article.py --json --mode wechat article.md

# 查看可用模式
python3 scripts/lint_article.py --list-modes

# 使用团队覆盖配置
python3 scripts/lint_article.py --config custom-profiles.json --mode technical article.md
```

`ERROR` 是必须修复的问题。`WARN` 需要人工判断；`--strict` 会让警告也返回失败。

## 扩展配置

默认配置位于 `config/profiles.json`。自定义文件采用递归覆盖：只需要写要修改的字段，未出现的字段继续使用默认值。

例如，为技术稿降低段落长度提醒阈值，并增加一个团队禁用套话：

```json
{
  "modes": {
    "technical": {
      "lint": {
        "paragraph_max_han": 180
      }
    }
  },
  "lexicon": {
    "blocking_phrases": [
      "团队自定义套话"
    ]
  }
}
```

数组字段使用“替换”语义，便于团队完整控制词表；对象字段递归合并。

## 目录结构

```text
zlab-writer/
├── SKILL.md
├── README.md
├── config/
│   └── profiles.json
├── examples/
│   └── mode-requests.md
├── references/
│   ├── design-decisions.md
│   ├── layout-and-visuals.md
│   ├── material-and-truth.md
│   ├── revision.md
│   ├── scene-modes.md
│   ├── technical-article-workflow.md
│   └── voice-and-structure.md
├── scripts/
│   └── lint_article.py
└── tests/
    ├── fixtures/
    └── test_linter.py
```

## 测试

```bash
python3 -m unittest discover -s tests -v
```

## 设计来源与边界

本 Skill 分析并吸收了 [human-writing](https://github.com/KKKKhazix/human-writing) 中高杠杆的方法，包括材料门槛、现实与虚构分流、逐段推进、语义级模板识别和节奏统计。具体规则、模式系统、配置结构、实现和测试均按 ZLab 的技术写作与多场景需求重新设计，没有把上游提示词或脚本机械复制进来。

详细取舍见 `references/design-decisions.md`。
