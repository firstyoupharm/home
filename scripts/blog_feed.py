"""퍼스트유팜 홈페이지 「블로그 최신 글」 자동 갱신.

GitHub Actions에서 실행한다. 토큰이 필요 없다(네이버 블로그 공개 RSS 사용).
  python scripts/blog_feed.py
카테고리마다 최신 글 COUNT개를 index.html 의 BLOG 마커 사이에 정적 HTML로 넣고,
대표 이미지는 images/blog/ 에 작은 webp로 저장한다.
"""
import html
import io
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INDEX = ROOT / 'index.html'
IMG_DIR = ROOT / 'images' / 'blog'
BLOG_ID = 'firstyoupharm'
RSS = f'https://rss.blog.naver.com/{BLOG_ID}.xml'
COUNT = 3
THUMB = 160
START, END = '<!--BLOG:START-->', '<!--BLOG:END-->'
# (RSS 카테고리 이름, 홈페이지 제목, 작은 설명, 카테고리 번호)
CATS = [
    ('메디컬정보', '메디컬정보', '원장님 브리핑', 12),
    ('나의건강노트', '건강정보', '나의건강노트', 6),
]


def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'firstyoupharm-site'})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def clean_title(t):
    t = re.sub(r'^\s*\[[^\]]+\]\s*', '', t or '')
    return re.sub(r'\s+', ' ', t).strip()


def save_thumb(data, path):
    from PIL import Image
    im = Image.open(io.BytesIO(data)).convert('RGB')
    w, h = im.size
    s = min(w, h)
    im = im.crop(((w - s) // 2, (h - s) // 2, (w - s) // 2 + s, (h - s) // 2 + s))
    im = im.resize((THUMB, THUMB), Image.LANCZOS)
    im.save(path, 'WEBP', quality=80, method=6)


def collect():
    root = ET.fromstring(get(RSS))
    picked = {c[0]: [] for c in CATS}
    for it in root.findall('./channel/item'):
        cat = (it.findtext('category') or '').replace('\xa0', ' ').strip()
        if cat not in picked or len(picked[cat]) >= COUNT:
            continue
        m = re.search(rf'/{BLOG_ID}/(\d+)', it.findtext('link') or '')
        if not m:
            continue
        desc = it.findtext('description') or ''
        img = re.search(r'<img[^>]+src="([^"]+)"', desc)
        try:
            date = parsedate_to_datetime(it.findtext('pubDate')).strftime('%Y.%m.%d')
        except (TypeError, ValueError):
            date = ''
        picked[cat].append({'id': m.group(1), 'title': clean_title(it.findtext('title')),
                            'date': date, 'img': img.group(1) if img else ''})
    return picked


def render(picked):
    cols = []
    for cat, label, sub, no in CATS:
        lis = []
        for p in picked[cat]:
            thumb = (f'<img src="images/blog/{p["id"]}.webp" width="{THUMB}" height="{THUMB}" '
                     f'loading="lazy" decoding="async" alt="">' if p['has_img'] else '<span class="bph"></span>')
            lis.append(
                f'<li><a href="https://blog.naver.com/{BLOG_ID}/{p["id"]}" target="_blank" rel="noopener">'
                f'{thumb}<span class="bt">{html.escape(p["title"])}</span>'
                f'<time class="bd">{p["date"]}</time></a></li>')
        cols.append(
            f'<div class="bcol"><div class="bhead"><h3>{label} <small>{sub}</small></h3>'
            f'<a href="https://blog.naver.com/PostList.naver?blogId={BLOG_ID}&amp;categoryNo={no}" '
            f'target="_blank" rel="noopener">전체 보기 <span aria-hidden="true">↗</span></a></div>'
            f'<ul class="blist">{"".join(lis)}</ul></div>')
    return (f'{START}\n  <div class="blogfeed" aria-label="블로그 최신 글">{"".join(cols)}</div>\n  {END}')


def main():
    picked = collect()
    if not any(picked.values()):
        raise SystemExit('블로그 글을 받지 못했습니다. 바꾸지 않습니다.')
    IMG_DIR.mkdir(parents=True, exist_ok=True)
    keep = set()
    for cat in picked:
        for p in picked[cat]:
            out = IMG_DIR / f'{p["id"]}.webp'
            p['has_img'] = out.exists()
            if not out.exists() and p['img']:
                try:
                    save_thumb(get(p['img']), out)
                    p['has_img'] = True
                except Exception as e:  # 이미지 하나 실패해도 글 목록은 갱신
                    print(f'::warning::대표 이미지 저장 실패 {p["id"]}: {e}')
            if p['has_img']:
                keep.add(out.name)
    for f in IMG_DIR.glob('*.webp'):
        if f.name not in keep:
            f.unlink()
    s = INDEX.read_text(encoding='utf-8')
    i, j = s.find(START), s.find(END)
    if i < 0 or j < 0:
        raise SystemExit('index.html 에 BLOG 마커가 없습니다.')
    new = s[:i] + render(picked) + s[j + len(END):]
    if new != s:
        INDEX.write_text(new, encoding='utf-8')
    print('반영: ' + ', '.join(f'{c[1]} {len(picked[c[0]])}개' for c in CATS))


if __name__ == '__main__':
    sys.exit(main())
