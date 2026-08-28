---
name: epub-to-obsidian
description: 将 EPUB 电子书转换为带 frontmatter 的 Obsidian Markdown 笔记并保存到待归类目录。支持脚注保留/删除、标题层级调整（一级标题用书名）、正文插图提取、多书合集自动拆分、转换后自动校验。处理 calibre 拆字标签、脚注图标与正文插图区分、NFD/NFC 中文文件名编码等坑。
---

# EPUB → Obsidian Markdown 转换

将 `.epub` 文件转换为结构化 Markdown 笔记，保存为带 frontmatter 的 Obsidian Markdown 笔记（默认输出目录 `1-输入/02-待归类/`，可用 `--out` 修改）。

## 触发场景

- 用户提供 `.epub` 文件要求"转换为 markdown 保存到 Obsidian"
- 待归类目录出现 `.epub` 附件需要转笔记
- 需要批量处理多书合集 EPUB（自动拆分）

## 核心流程

1. **探查结构**（先看再写，避免转换后返工）
   - EPUB 是 zip 包：`python3 -c "import zipfile; z=zipfile.ZipFile('x.epub'); print('\n'.join(z.namelist()))"`
   - 读 `content.opf`：`dc:title`/`dc:creator`/`dc:publisher`/`dc:date` + `<spine>` 决定章节顺序
   - 读 `toc.ncx`：`<navPoint><text>` 拿准确章节标题（比文件名可靠）
   - 抽查 1 个章节 xhtml 的 body 结构（标题标签、段落、脚注、图片形态）

2. **转换**（用 `scripts/epub_to_md.py`）
   - 按 spine 顺序遍历章节，HTML → Markdown
   - 元数据写入 frontmatter（title/author 用 opf 的 dc: 字段）
   - 输出 `<书名>.md`（默认 `1-输入/02-待归类/`，可用 `--out` 指定），图片提取到同目录 `<书名>-附件/`
   - **多书合集**：自动检测所有 content.opf 并逐本输出；根目录的"汇总 OPF"（spine 是子书的超集）会被自动跳过

3. **校验**（脚本自动输出 + 人工复核）
   - 脚本自动：图片引用↔附件一致性、残留 HTML/实体扫描、原书含图但提取为 0 的告警、空章节告警
   - 人工：脚注引用 `[^n]` 与定义 `[^n]:` 一一对应（保留脚注时）
   - 人工：标题层级 `# 书名` → `## 部分` → `### 章节`
   - 人工：Obsidian 索引验证：`obsidian search query="关键词"`

4. **写入与汇报**
   - 中文文件名写入走 Python（`open(path,'w',encoding='utf-8')`），避免 shell heredoc 编码问题
   - 汇报：保存路径 + 结构摘要 + 校验结果

## 关键坑（实战教训）

### 1. calibre 拆字标签
calibre 生成的 EPUB 把每个字符拆成独立 `<b>/<i>/<span>` 标签（96/97 个 b 是单字）。**必须剥掉标签只保留文本**，不要试图保留加粗/斜体格式。

### 2. 脚注图标 vs 正文插图
脚注引用是 `<sup><a epub:type="noteref" href="#footnote-x"><img src="../images/image_000.png"></a></sup>`，其中 img 是**重复的脚注图标**（一本书可能 314 次），**不要提取**。只有非 `<sup>` 内的 `<img>` 才是正文插图。判断方法：正则先把 `<sup>...</sup>` 整体剔除后再找 img。

### 3. 图片路径多位置
正文插图在 `EPUB/images/`，但封面 `cover.jpeg` 可能在 EPUB 根目录。复制时先查 `EPUB/images/`，不存在再回退根目录。

### 4. 连续 h1 合并
部分页常有连续两个 h1（"第一部分"+"幸福"），且中间夹空行。要跳过空行合并为 `# 第一部分 幸福`。

### 5. NFD/NFC 中文文件名（macOS）
- `os.listdir` 返回 NFD，脚本里写的中文字符串是 NFC
- 查找文件用 `unicodedata.normalize('NFD', name) == unicodedata.normalize('NFD', target)` 匹配
- 写入用 Python 直接 `open()`，不要用 shell heredoc + 中文路径拼接
- 排查"文件消失"类问题：先 `ls -lb`（-b 显示转义）确认真实文件名，再对比编码

### 6. 不规范的 HTML
部分 EPUB 有未闭合 `<i>` 等标签（正则贪婪匹配会吞掉大段内容）。用非贪婪 + 限定标签内容处理，或先移除已知坏标签。转换后必须抽查段落完整性。

## 默认行为

- **不要脚注**：默认删除全部脚注。保留时用 `--keep-footnotes` 参数
- **标题层级**：一级标题 = 书名 `# 书名`，其余标题相应降级（部分 `##`、章节 `###`）
- **保存位置**：默认 `1-输入/02-待归类/`，可用 `--out` 参数修改
- **frontmatter**：`title/author/publisher/aliases/tags/up/创建时间/修改时间/source`，tags 含 `#读书`
- **附件目录**：`<书名>-附件/`（与 md 同级，相对路径引用）

## 脚本用法

```bash
# 基本转换（默认：无脚注、书名一级标题）
python3 scripts/epub_to_md.py input.epub --out "1-输入/02-待归类"

# 保留脚注
python3 scripts/epub_to_md.py input.epub --keep-footnotes --out "1-输入/02-待归类"
```

脚本输出：`<书名>.md` + `<书名>-附件/`（图片），并打印章节数、脚注数、图片数、校验摘要（图片一致性 / HTML 残留 / 缺失告警）。

## 回归测试

```bash
python3 test/run_test.py
```

覆盖已知坑：单书 href 在前（manifest 属性顺序）、图片目录非标准位置、多书合集 + 根汇总 OPF。改脚本后必须跑一遍。
