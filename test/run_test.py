#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""epub_to_md.py 回归测试
覆盖已知坑（2026-08-28 实战教训）:
  1. 单书 EPUB：item 为 href 在前、id 在后（早期 calibre 导出）
  2. 图片目录不在 EPUB/images（在 images/）
  3. 多书合集：子目录各自 OPF + 根目录汇总 OPF（应跳过汇总）
用法: python3 run_test.py [--keep]
"""
import os, sys, shutil, subprocess, tempfile, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, '..', 'scripts', 'epub_to_md.py')
FAKE_JPEG = b'\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9'  # 最小 jpeg 头

def make_epub(path, books):
    """books: list of dicts {opf_dir, title, chapters:[{name, body, imgs:[src]}], imgs:{name:bytes}, item_href_first:bool}
    生成单书或合集 EPUB（books 长度>1 时模拟多书+根汇总）。"""
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('mimetype', 'application/epub+zip', compress_type=zipfile.ZIP_STORED)
        if len(books) == 1:
            _write_book(z, books[0], '')
        else:
            # 子书 + 根汇总 OPF（spine = 全部章节，模拟"重来三部合集"结构）
            root_chapters = []
            for i, b in enumerate(books):
                _write_book(z, b, f'{i+1}/')
                for ch in b['chapters']:
                    root_chapters.append((b, ch))
            _write_opf(z, '', '合集', root_chapters, None)

def _write_book(z, b, prefix):
    for name, data in b.get('imgs', {}).items():
        z.writestr(f'{prefix}images/{name}', data)
    chs = b['chapters']
    for j, ch in enumerate(chs):
        img_tags = ''.join(f'<img src="{s}"/>' for s in ch.get('imgs', []))
        body = f"<html><body><h1>{ch['name']}</h1>{img_tags}<p>{ch['body']}</p></body></html>"
        z.writestr(f'{prefix}text/part{j:04d}.html', body)
    _write_opf(z, prefix, b['title'], chs, b.get('item_href_first'))

def _write_opf(z, prefix, title, chapters, item_href_first):
    items = []
    itemrefs = []
    for j, ch in enumerate(chapters):
        iid = f'id{j+1}'
        href = f'text/part{j:04d}.html'
        if item_href_first:
            items.append(f'<item href="{href}" id="{iid}" media-type="application/xhtml+xml"/>')
        else:
            items.append(f'<item id="{iid}" href="{href}" media-type="application/xhtml+xml"/>')
        itemrefs.append(f'<itemref idref="{iid}"/>')
    opf = f'''<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="2.0">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:title>{title}</dc:title>
    <dc:creator>测试作者</dc:creator>
    <dc:language>zh</dc:language>
  </metadata>
  <manifest>
    {''.join(items)}
  </manifest>
  <spine toc="ncx">
    {''.join(itemrefs)}
  </spine>
</package>'''
    z.writestr(f'{prefix}content.opf', opf)

def run_case(name, books, expect_books, expect_chapters):
    tmp = tempfile.mkdtemp(prefix='epubtest_')
    epub = os.path.join(tmp, 'test.epub')
    make_epub(epub, books)
    out = os.path.join(tmp, 'out')
    r = subprocess.run([sys.executable, SCRIPT, epub, '--out', out],
                       capture_output=True, text=True)
    stdout = r.stdout
    mds = [f for f in os.listdir(out) if f.endswith('.md')] if os.path.isdir(out) else []
    ok = True
    issues = []
    if len(mds) != expect_books:
        ok = False
        issues.append(f'书数量: 期望 {expect_books}, 实际 {len(mds)} -> {mds}')
    for md in mds:
        content = open(os.path.join(out, md), encoding='utf-8').read()
        ch = len(re_find_heads(content))
        if expect_chapters and ch < expect_chapters:
            ok = False
            issues.append(f'{md}: 章节数过少 {ch} < {expect_chapters}')
        if '<' in content and re_search_tag(content):
            ok = False
            issues.append(f'{md}: 残留 HTML 标签')
        if '![图片1]' in content and not os.path.exists(os.path.join(out, md.replace('.md', '-附件'), '图片1.jpg')):
            ok = False
            issues.append(f'{md}: 图片引用但附件缺失')
    print(('✅' if ok else '❌'), name)
    for i in issues:
        print('   ', i)
    if not ok:
        print('    --- 脚本输出 ---')
        print('   ', stdout[:1500])
    shutil.rmtree(tmp)
    return ok

def re_find_heads(content):
    return [l for l in content.split('\n') if l.startswith('## ') or l.startswith('### ')]

def re_search_tag(content):
    import re
    return re.search(r'<[a-zA-Z/][^>]*>', content)

if __name__ == '__main__':
    results = []
    # 用例1：单书，item href 在前（回归历史 bug），图片在 images/ 下
    results.append(run_case(
        '单书 + href在前 + images/ 图片目录',
        [{'title': '测试书一', 'chapters': [
             {'name': '第一章', 'body': '内容甲', 'imgs': ['../images/图片1.jpg']},
             {'name': '第二章', 'body': '内容乙'},
         ], 'imgs': {'图片1.jpg': FAKE_JPEG}, 'item_href_first': True}],
        expect_books=1, expect_chapters=2))

    # 用例2：多书合集 + 根汇总 OPF（应只输出 2 本子书）
    results.append(run_case(
        '多书合集 + 根汇总OPF',
        [{'title': '子书甲', 'chapters': [{'name': '甲一', 'body': 'A'}], 'imgs': {}},
         {'title': '子书乙', 'chapters': [{'name': '乙一', 'body': 'B'}, {'name': '乙二', 'body': 'C'}], 'imgs': {}}],
        expect_books=2, expect_chapters=1))

    print()
    print('全部通过' if all(results) else f'{results.count(False)} 个用例失败')
    sys.exit(0 if all(results) else 1)
