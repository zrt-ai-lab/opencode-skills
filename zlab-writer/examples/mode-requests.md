# 模式调用示例

这些示例说明如何选择模式，不是要求逐字复制的提示词模板。

## 技术文章

```text
使用 zlab-writer，mode=technical，truth=factual，opinion=sharp。
根据官方规范和当前代码，写一篇 MCP 版本变化解读。先讲行为差异，再解释协议名词；把确认事实、推断和作者判断分开。
```

## 微信公众号

```text
使用 zlab-writer，mode=wechat，truth=factual，density=standard。
把这份调研改成普通读者能看懂的公众号文章。第一屏给真实信息，不用暖场；标题写主题和结论。
```

## 非虚构书稿

```text
使用 zlab-writer，mode=book，truth=factual，opinion=restrained。
重写这一章。保留人物、时间线和引语来源，删掉重复解释；这一章结束时要让读者明白旧方案为什么失效。
```

## 混合书稿

```text
使用 zlab-writer，mode=book，truth=hybrid。
史实部分不得改动；我用【虚构】标出的段落允许补场景和对白。虚构细节不能用来证明现实结论。
```

## 朋友圈

```text
使用 zlab-writer，mode=moments，truth=factual，density=compact，analogy=off。
根据这次发布结果写一条朋友圈。只写一件事、一个具体变化和一个判断，不加标题，不做宏大升华。
```

## 改稿

```text
使用 zlab-writer 审这篇文章。先标出事实风险、重复段落和模板化动作，再直接改稿。保留我的核心立场，不要把尖锐判断磨成中性总结。
```
