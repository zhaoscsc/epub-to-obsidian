<p align="center">
  <a href="README.md">English</a> |
  <a href="README.zh-CN.md">简体中文</a>
</p>

# epub-to-obsidian

将 EPUB 电子书转换为带 frontmatter 的 Obsidian Markdown 笔记——支持元数据、插图提取、多书合集自动拆分、转换后自动校验。针对真实中文 EPUB 的各种坑做了实战加固。

## 为什么需要它

通用转换工具（pandoc、calibre）输出的是普通 Markdown，**不是 Obsidian 笔记**：没有 frontmatter、没有附件目录，而且遇到真实世界中文 EPUB 的脏 HTML 就会出错。本工具经过多本中文书实战转换的打磨，处理了通用工具忽略的各种痛点。

## 功能特性

- **Obsidian 即用输出**：frontmatter（`title/author/publisher/tags/up/创建时间/修改时间/source`）、书名作一级标题的层级、插图提取到同级 `<书名>-附件/` 目录并用相对路径引用
- **多书合集**：自动检测 EPUB 内所有 `content.opf` 并逐本转换；自动跳过根目录"汇总 OPF"（其 spine 是子书的超集）
- **实战应对中文 EPUB 的坑**：
  - calibre 拆字标签（每个字符被拆成独立 `<b>/<i>/<span>`）
  - 脚注图标 vs 正文插图（`<sup>` 内的脚注图标不提取）
  - macOS NFD/NFC 中文文件名编码
  - OPF manifest 中 `<item>` 为 `href` 在前、`id` 在后（早期 calibre 导出）
  - 图片目录不在 `EPUB/images` 下的情况
- **脚注**：默认删除，`--keep-footnotes` 保留
- **转换后自动校验**：图片引用↔附件一致性、残留 HTML/实体扫描、原书含图但提取为 0 的告警、空章节告警
- **内置回归测试**（`test/run_test.py`）

## 安装

作为 Claude Code / agent skill 使用：

```bash
# 软链接或复制到你的 skills 目录，例如：
ln -s "$(pwd)" ~/.agents/skills/epub-to-obsidian
```

然后通过自然语言触发，例如：
> 把这个 epub 转成 markdown 保存到 Obsidian

## 用法

```bash
# 基本转换（默认：无脚注、书名一级标题）
python3 scripts/epub_to_md.py input.epub --out "1-输入/02-待归类"

# 保留脚注
python3 scripts/epub_to_md.py input.epub --keep-footnotes --out "1-输入/02-待归类"
```

输出：`<书名>.md` + `<书名>-附件/`（图片），并打印校验摘要（图片一致性 / HTML 残留 / 缺失告警）。

### 多书合集

直接传入合集 EPUB，子书会被自动检测并逐本转换：

```bash
python3 scripts/epub_to_md.py "重来三部合集.epub" --out "1-输入/02-待归类"
# 📚 检测到 3 部子书（合集），逐本转换...
```

## 测试

```bash
python3 test/run_test.py
```

覆盖：单书 `href` 在前 `id` 在后的 manifest、非标准图片目录、多书合集 + 根汇总 OPF。修改脚本后必须运行。

## 许可证

MIT
