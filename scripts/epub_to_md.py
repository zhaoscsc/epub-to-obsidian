#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""EPUB -> Obsidian Markdown 转换脚本
用法:
  python3 epub_to_md.py <input.epub> [--out <输出目录>] [--keep-footnotes] [--no-cover]

默认行为:
  - 输出 <书名>.md + <书名>-附件/（正文插图）到 --out（默认当前目录）
  - 支持多书合集：自动检测所有 content.opf（根目录 + 子目录），逐本输出
  - 删除全部脚注（保留用 --keep-footnotes）
  - 标题层级: # 书名 -> ## 部分/序/导言 -> ### 章节
  - frontmatter 含 title/author/tags/up/创建时间/修改时间/source

v2 改进（2026-08-28）:
  - OPF 用 ElementTree 解析（manifest/spine），正则仅作 fallback
  - 图片路径按章节文件相对位置解析，不再硬编码 EPUB/images
  - 自动检测多书合集并逐本转换
  - 校验增强：图片引用↔附件一致性、残留 HTML 扫描、原书有图但提取 0 告警
"""
import os, re, sys, html as H, shutil, zipfile, datetime, argparse
import xml.etree.ElementTree as ET

SKIP_BASENAMES = {'titlepage.xhtml', 'cover.xhtml', 'toc.xhtml', 'nav.xhtml'}
OPF_NAMES = ('content.opf', 'package.opf', 'book.opf')


def localname(tag):
    """'{}tag' -> 'tag'；无命名空间时原样返回"""
    return tag.split('}')[-1]


# ---------------- OPF 解析（ElementTree，正则 fallback） ----------------

def parse_opf(opf_path):
    """返回 (meta, spine_items)；spine_items 为相对 opf 所在目录的章节路径列表。
    meta: {'title','creator','publisher','language','date','identifier'}"""
    meta = {}
    spine = []
    try:
        root = ET.parse(opf_path).getroot()
        # dc 元数据（按 localname 匹配，兼容有无命名空间）
        for el in root.iter():
            ln = localname(el.tag)
            if ln in ('title', 'creator', 'publisher', 'language', 'date', 'identifier') and ln not in meta:
                txt = (el.text or '').strip()
                if txt:
                    meta[ln] = txt
        # manifest: id -> href
        manifest = {}
        for el in root.iter():
            if localname(el.tag) == 'item' and el.get('id') and el.get('href'):
                manifest[el.get('id')] = el.get('href')
        # spine: itemref idref 顺序
        opf_dir = os.path.dirname(opf_path)
        for el in root.iter():
            if localname(el.tag) == 'itemref' and el.get('idref'):
                href = manifest.get(el.get('idref'))
                if href:
                    full = os.path.normpath(os.path.join(opf_dir, href))
                    if os.path.exists(full):
                        spine.append(full)
    except ET.ParseError:
        pass
    # fallback：正则解析（兼容非规范 XML）
    if not spine:
        s = open(opf_path, encoding='utf-8', errors='ignore').read()
        if not meta:
            for tag in ('title', 'creator', 'language', 'publisher', 'date', 'identifier'):
                mm = re.findall(r'<dc:%s[^>]*>(.*?)</dc:%s>' % (tag, tag), s, re.S)
                if mm:
                    meta[tag] = H.unescape(re.sub(r'<[^>]+>', '', mm[0])).strip()
        manifest = dict(re.findall(r'<item\s+[^>]*id="([^"]+)"[^>]*href="([^"]+)"', s))
        # 兼容 href 在前、id 在后的 item（如某些 calibre/早期导出），统一为 {id: href}
        manifest.update({v: k for k, v in re.findall(r'<item\s+[^>]*href="([^"]+)"[^>]*id="([^"]+)"', s)})
        opf_dir = os.path.dirname(opf_path)
        for sid in re.findall(r'<itemref\s+[^>]*idref="([^"]+)"', s):
            href = manifest.get(sid)
            if href:
                full = os.path.normpath(os.path.join(opf_dir, href))
                if os.path.exists(full):
                    spine.append(full)
    return meta, spine


def find_books(work):
    """扫描解压目录中的所有 OPF，返回 [(meta, spine), ...]。
    - 根目录 OPF 优先，其余按路径排序
    - 合集去重：若某 OPF 的 spine 是另一 OPF 的超集（汇总/容器），则跳过它
      （典型：合集 EPUB 根目录的 content.opf 汇总全部章节，子目录各自独立）"""
    found = []
    for dirpath, dirnames, filenames in os.walk(work):
        for fn in filenames:
            if fn.lower() in OPF_NAMES:
                found.append(os.path.join(dirpath, fn))
    if not found:
        return []
    # 根目录的 OPF 排最前，其余按路径排序
    root_opf = [p for p in found if os.path.dirname(p) == work]
    others = sorted(p for p in found if os.path.dirname(p) != work)
    order = root_opf + others

    parsed = [(p, parse_opf(p)) for p in order]
    # 超集去重：spine 集合包含另一本书全部章节 -> 汇总 OPF，跳过
    result = []
    for p, (meta, spine) in parsed:
        if not spine:
            continue
        s_set = set(spine)
        redundant = False
        for _, (_, other_spine) in parsed:
            if other_spine and other_spine != spine and s_set.issuperset(other_spine):
                redundant = True
                break
        if redundant:
            print(f'  ↪ 跳过汇总 OPF（章节已包含在子书中）: {os.path.relpath(p, work)}')
            continue
        result.append((meta, spine))
    return result


# ---------------- HTML -> Markdown ----------------

def strip_tags(t):
    return re.sub(r'<[^>]+>', '', t)


def clean_text(t):
    t = H.unescape(strip_tags(t))
    return re.sub(r'\s+', ' ', t).strip()


def clean_block(t):
    t = H.unescape(strip_tags(t))
    lines = [re.sub(r'^\s+|\s+$', '', l) for l in t.split('\n')]
    return '\n'.join(l for l in lines if l)


def convert_xhtml(path, work, att_dir, copied, note_seq, footnotes, keep):
    """单个章节 xhtml -> markdown 字符串。path 为绝对路径。"""
    html = open(path, encoding='utf-8', errors='ignore').read()
    m = re.search(r'<body[^>]*>(.*?)</body>', html, re.S)
    body = m.group(1) if m else html

    # 1. 提取脚注定义（keep 时才需要，但先提取避免 noteref 悬挂）
    fn_map = {}
    if keep:
        for am in re.finditer(r'<aside[^>]*\bid="([^"]+)"[^>]*>(.*?)</aside>', body, re.S):
            fn_map[am.group(1)] = clean_block(am.group(2))
    # 2. noteref -> [^n]（不保留脚注时直接删除）
    def repl_note(mo):
        nonlocal note_seq
        fid = mo.group(1)
        if keep:
            note_seq += 1
            footnotes.append((note_seq, fid, fn_map.get(fid, '')))
            return f'[^{note_seq}]'
        return ''
    body = re.sub(r'<sup[^>]*>\s*<a[^>]*href="#([^"]+)"[^>]*>.*?</a>\s*</sup>', repl_note, body, flags=re.S)
    body = re.sub(r'<aside[^>]*>.*?</aside>', '', body, flags=re.S)

    # 3. 正文插图：按章节文件相对位置解析 src，回退到常见图片目录
    chapter_dir = os.path.dirname(path)
    def repl_img(mo):
        src = mo.group(1)
        name = os.path.basename(src)
        alt = re.search(r'alt="([^"]*)"', mo.group(0))
        if alt and ('注' in alt.group(1) or 'note' in alt.group(1).lower()):
            return ''
        # 候选路径：1) 章节相对位置  2) work 根  3) work/images  4) work/EPUB/images
        candidates = [
            os.path.normpath(os.path.join(chapter_dir, src)),
            os.path.join(work, name),
            os.path.join(work, 'images', name),
            os.path.join(work, 'EPUB', 'images', name),
        ]
        imgpath = next((p for p in candidates if os.path.exists(p)), None)
        if imgpath:
            if name not in copied:
                shutil.copy(imgpath, os.path.join(att_dir, name))
                copied.add(name)
            return f'\n\n![{name}]({os.path.basename(att_dir)}/{name})\n\n'
        return ''
    body = re.sub(r'<img[^>]*src="([^"]+)"[^>]*>', repl_img, body)

    # 4. 标题
    body = re.sub(r'<h([1-6])[^>]*>(.*?)</h\1>',
                  lambda m: f'\n\n{"#"*int(m.group(1))} {clean_text(m.group(2))}\n\n', body, flags=re.S)
    # 5. 段落
    body = re.sub(r'<p[^>]*>', '\n\n', body)
    body = re.sub(r'</p>', '\n\n', body)
    # 6. 剩余标签剥除
    body = re.sub(r'<br\s*/?>', '\n', body)
    body = re.sub(r'<[^>]+>', '', body)
    body = H.unescape(body)
    # 7. 规整空白
    out, blank = [], False
    for l in body.split('\n'):
        s = l.strip()
        if not s:
            if not blank:
                out.append('')
            blank = True
        else:
            out.append(l.rstrip())
            blank = False
    return '\n'.join(out).strip()


def merge_h1(text):
    """合并连续的一级标题（可跨空行），如 第一部分 + 幸福 -> 第一部分 幸福"""
    lines = text.split('\n')
    res, i = [], 0
    while i < len(lines):
        m1 = re.match(r'^# (.+)$', lines[i])
        if m1:
            j = i + 1
            while j < len(lines) and not lines[j].strip():
                j += 1
            if j < len(lines):
                m2 = re.match(r'^# (.+)$', lines[j])
                if m2:
                    res.append('# ' + m1.group(1) + ' ' + m2.group(1))
                    i = j + 1
                    continue
        res.append(lines[i])
        i += 1
    return '\n'.join(res)


def demote_headings(text):
    """标题整体降一级：## -> ###，### -> ####（一级标题 -> ##，由书名占据 #）"""
    out = []
    for l in text.split('\n'):
        m = re.match(r'^(#{1,6}) ', l)
        if m:
            l = '#' + l
        out.append(l)
    return '\n'.join(out)


# ---------------- 单本书转换 ----------------

def convert_book(work, meta, spine, epub_name, out_dir, keep_footnotes):
    title = meta.get('title') or os.path.splitext(os.path.basename(epub_name))[0]
    author = meta.get('creator', '')
    publisher = meta.get('publisher', '')
    fname = re.sub(r'[\\/:*?"<>|]', '', title).strip() or '未命名书籍'
    md_path = os.path.join(out_dir, fname + '.md')
    att_dir = os.path.join(out_dir, fname + '-附件')
    os.makedirs(att_dir, exist_ok=True)

    parts, footnotes, copied = [], [], set()
    note_seq = 0
    raw_img_count = 0
    for sp in spine:
        if os.path.basename(sp).lower() in SKIP_BASENAMES:
            continue
        raw = open(sp, encoding='utf-8', errors='ignore').read()
        raw_img_count += len(re.findall(r'<img\b', re.sub(r'<sup[^>]*>.*?</sup>', '', raw, flags=re.S)))
        md = convert_xhtml(sp, work, att_dir, copied, note_seq, footnotes, keep=keep_footnotes)
        if md:
            parts.append(md)
        else:
            print(f'  ⚠️ 空章节（可能解析失败）: {os.path.relpath(sp, work)}')

    merged = [merge_h1(p) for p in parts]

    today = datetime.date.today().strftime('%Y-%m-%d')
    fm_lines = ['---', 'aliases: []', f'tags: [#读书]', f'up: {out_dir}', f'创建时间: {today}', f'修改时间: {today}']
    if title:
        fm_lines.insert(1, f'title: {title}')
    if author:
        fm_lines.insert(2, f'author: {author}')
    if publisher:
        fm_lines.insert(3, f'publisher: {publisher}')
    fm_lines.append(f'source: {os.path.basename(epub_name)}')
    fm_lines.append('---')
    frontmatter = '\n'.join(fm_lines) + '\n\n'

    body = '\n\n---\n\n'.join(merged)
    body = '# ' + title + '\n\n' + '> [!note] 元数据\n> 作者：%s ｜ 出版社：%s\n\n' % (author or '-', publisher or '-') + demote_headings(body)

    if keep_footnotes and footnotes:
        fn_lines = ['## 注释\n']
        for seq, fid, content in footnotes:
            fn_lines.append(f'[^{seq}]: {content}')
        body += '\n\n---\n\n' + '\n\n'.join(fn_lines)

    doc = frontmatter + body
    with open(md_path, 'w', encoding='utf-8') as f:
        f.write(doc)

    # ---------- 校验 ----------
    refs = re.findall(r'\[\^(\d+)\](?!:)', doc)
    defs = re.findall(r'\[\^(\d+)\]:', doc)
    print(f'输出: {md_path}')
    print(f'章节数: {len(merged)} | 脚注引用: {len(refs)} | 脚注定义: {len(defs)}')
    print(f'图片: {len(copied)} 张 | 原始正文含图: {raw_img_count} 处')
    print(f'字节: {os.path.getsize(md_path)}')

    # 校验1：图片引用 ↔ 附件
    ref_imgs = set(re.findall(r'!\[[^\]]*\]\(([^)]+)\)', doc))
    bad = [r for r in ref_imgs if not os.path.exists(os.path.join(out_dir, r))]
    if bad:
        print(f'  ⚠️ 图片引用缺失: {bad}')
    elif ref_imgs:
        print('  图片校验: ✓ 引用/附件一致')
    # 校验2：图片缺失告警
    if raw_img_count > 0 and not copied:
        print('  ⚠️ 原书正文含图但提取为 0！请检查图片路径/alt 过滤规则')
    # 校验3：残留 HTML / 实体
    leftover = re.findall(r'<[a-zA-Z/][^>]*>', doc)
    entities = re.findall(r'&(?:#\d+|nbsp|amp|lt|gt|quot);', doc)
    if leftover:
        print(f'  ⚠️ 残留 HTML 标签 {len(leftover)} 处（前3: {leftover[:3]}）')
    if entities:
        print(f'  ⚠️ 残留 HTML 实体 {len(entities)} 处')
    if not leftover and not entities:
        print('  HTML/实体校验: ✓ 无残留')
    # 校验4：脚注
    if keep_footnotes and len(set(refs)) != len(set(defs)):
        print('  ⚠️ 脚注引用与定义数量不一致!')
    elif keep_footnotes:
        print('  脚注校验: ✓ 引用/定义一一对应')
    return md_path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('epub')
    ap.add_argument('--out', default='.', help='输出目录')
    ap.add_argument('--keep-footnotes', action='store_true', help='保留脚注（默认删除）')
    ap.add_argument('--no-cover', action='store_true', help='不输出封面图')
    args = ap.parse_args()

    epub_path = os.path.abspath(args.epub)
    out_dir = os.path.abspath(args.out)
    os.makedirs(out_dir, exist_ok=True)

    work = os.path.join('/tmp', 'epub2md_' + os.path.basename(epub_path).replace('.', '_'))
    if os.path.exists(work):
        shutil.rmtree(work)
    os.makedirs(work)
    with zipfile.ZipFile(epub_path) as z:
        z.extractall(work)

    books = find_books(work)
    if not books:
        print('⚠️ 未找到 content.opf，尝试按文件名回退...')
        # 回退：按文件名排序 xhtml
        xdir = os.path.join(work, 'EPUB/xhtml')
        if os.path.isdir(xdir):
            spine = sorted([os.path.join('EPUB/xhtml', f) for f in os.listdir(xdir) if f.endswith('.xhtml')])
            books = [({'title': os.path.splitext(os.path.basename(epub_path))[0]}, spine)]
        else:
            print('❌ 无法识别 EPUB 结构')
            sys.exit(1)

    if len(books) > 1:
        print(f'📚 检测到 {len(books)} 部子书（合集），逐本转换：')
    for i, (meta, spine) in enumerate(books, 1):
        if len(books) > 1:
            t = meta.get('title', f'子书{i}')
            print(f'--- [{i}/{len(books)}] {t} ---')
        convert_book(work, meta, spine, os.path.basename(epub_path), out_dir, args.keep_footnotes)


if __name__ == '__main__':
    main()
