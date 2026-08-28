<p align="center">
  <a href="README.md">English</a> |
  <a href="README.zh-CN.md">简体中文</a>
</p>

# epub-to-obsidian

Convert EPUB e-books into structured Obsidian Markdown notes — with frontmatter, extracted images, multi-book collection support, and automatic validation. Battle-tested against real-world Chinese EPUB quirks.

## Why this skill

Generic converters (pandoc, calibre) output plain Markdown but **don't produce Obsidian-ready notes**: no frontmatter, no attachment folder, and they break on the messy HTML that real-world Chinese EPUBs ship with. This tool was hardened through actual conversions of Chinese books and handles the pain points that generic tools ignore.

## Features

- **Obsidian-ready output**: frontmatter (`title/author/publisher/tags/up/创建时间/修改时间/source`), title hierarchy with book name as `#`, images extracted to a sibling `<书名>-附件/` folder with relative links
- **Multi-book collections**: auto-detects every `content.opf` in the EPUB and converts each sub-book separately; skips the root "summary OPF" whose spine is a superset of the sub-books
- **Battle-tested against Chinese EPUB quirks**:
  - calibre char-splitting tags (every char wrapped in `<b>/<i>/<span>`)
  - footnote icons vs. real illustrations (`<sup>`-wrapped footnote icons are not extracted)
  - macOS NFD/NFC Chinese filename encoding
  - `<item>` with `href` before `id` in OPF manifest (early calibre exports)
  - image directories outside `EPUB/images`
- **Footnotes**: removed by default, keep with `--keep-footnotes`
- **Automatic validation** after conversion: image reference ↔ attachment consistency, residual HTML/entity scan, warning when the source has images but 0 were extracted, empty-chapter warning
- **Regression tests** included (`test/run_test.py`)

## Installation

As a Claude Code / agent skill:

```bash
# Symlink or copy into your skills directory, e.g.:
ln -s "$(pwd)" ~/.agents/skills/epub-to-obsidian
```

Then trigger it with natural language, e.g.:
> 把这个 epub 转成 markdown 保存到 Obsidian

## Usage

```bash
# Basic conversion (default: no footnotes, book title as H1)
python3 scripts/epub_to_md.py input.epub --out "1-输入/02-待归类"

# Keep footnotes
python3 scripts/epub_to_md.py input.epub --keep-footnotes --out "1-输入/02-待归类"
```

Output: `<书名>.md` + `<书名>-附件/` (images), plus a printed validation summary (image consistency / HTML residue / missing-image warnings).

### Multi-book collections

Pass the collection EPUB directly — sub-books are auto-detected and converted one by one:

```bash
python3 scripts/epub_to_md.py "重来三部合集.epub" --out "1-输入/02-待归类"
# 📚 Detected 3 sub-books (collection), converting each...
```

## Tests

```bash
python3 test/run_test.py
```

Covers: single book with `href`-before-`id` manifest items, non-standard image directories, multi-book collection with root summary OPF. Run after any change to the script.

## License

MIT
