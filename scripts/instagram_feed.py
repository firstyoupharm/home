"""퍼스트유팜 홈페이지 인스타그램 갤러리 자동 갱신.

GitHub Actions에서 실행한다.
토큰 두 종류를 모두 받는다.
  - 통합 로그인(Unified login) 토큰(EAA…): graph.facebook.com, 2026년 이후 새 앱의 기본 방식
  - Instagram 로그인 토큰(IG…): graph.instagram.com, 60일마다 refresh 필요
  python scripts/instagram_feed.py fetch    -> 최신 게시물 6개로 index.html 갤러리와 images/ig/ 갱신
  python scripts/instagram_feed.py refresh  -> 장기 토큰을 60일 연장하고 새 토큰을 파일로 저장

토큰은 환경변수 IG_TOKEN 으로만 받는다. 화면(로그)에 토큰을 출력하지 않는다.
"""
import html
import io
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INDEX = ROOT / 'index.html'
IMG_DIR = ROOT / 'images' / 'ig'
COUNT = 6
WIDTH, HEIGHT = 480, 600  # 4:5
START, END = '<!--IG:START-->', '<!--IG:END-->'
PROFILE = 'https://www.instagram.com/firstyoupharm/'
API_IG = 'https://graph.instagram.com'
API_FB = 'https://graph.facebook.com'
IG_SVG = ('<svg class="chico" viewBox="0 0 32 32" aria-hidden="true" width="26" height="26"><defs><radialGradient id="igfeedgrad" cx="30%" cy="107%" r="150%"><stop offset="0" stop-color="#fdf497"/><stop offset=".05" stop-color="#fdf497"/><stop offset=".45" stop-color="#fd5949"/><stop offset=".6" stop-color="#d6249f"/><stop offset=".9" stop-color="#285AEB"/></radialGradient></defs><rect width="32" height="32" rx="8" fill="url(#igfeedgrad)"/><rect x="8" y="8" width="16" height="16" rx="4.6" fill="none" stroke="#fff" stroke-width="2"/><circle cx="16" cy="16" r="3.8" fill="none" stroke="#fff" stroke-width="2"/><circle cx="20.6" cy="11.4" r="1.15" fill="#fff"/></svg>')
TYPE_LABEL = {'VIDEO': '릴스', 'CAROUSEL_ALBUM': '카드뉴스', 'IMAGE': '이미지'}


def get_json(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'firstyoupharm-site'})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        body = e.read().decode('utf-8', 'replace')
        try:
            msg = json.loads(body).get('error', {}).get('message', body)
        except ValueError:
            msg = body
        raise SystemExit(f'Instagram API 오류 {e.code}: {msg[:300]}')


def get_bytes(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'firstyoupharm-site'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def alt_text(caption):
    for line in (caption or '').splitlines():
        line = re.sub(r'#\S+', '', line).strip()
        if line:
            return (line[:77] + '…') if len(line) > 78 else line
    return '퍼스트유팜 인스타그램 게시물'


def save_thumb(data, path):
    from PIL import Image
    im = Image.open(io.BytesIO(data)).convert('RGB')
    w, h = im.size
    target = WIDTH / HEIGHT
    if w / h > target:  # 가로가 길면 좌우를 자른다
        nw = int(h * target)
        im = im.crop(((w - nw) // 2, 0, (w - nw) // 2 + nw, h))
    else:  # 세로가 길면(릴스 9:16) 위아래를 자른다
        nh = int(w / target)
        top = max(0, (h - nh) // 2)
        im = im.crop((0, top, w, top + nh))
    im = im.resize((WIDTH, HEIGHT), Image.LANCZOS)
    im.save(path, 'WEBP', quality=78, method=6)


def render(items):
    lis = []
    for it in items:
        label = TYPE_LABEL.get(it['media_type'], '게시물')
        lis.append(
            f'<li><a href="{html.escape(it["permalink"])}" target="_blank" rel="noopener">'
            f'<img src="images/ig/{it["id"]}.webp" width="{WIDTH}" height="{HEIGHT}" loading="lazy" decoding="async" alt="{html.escape(it["alt"])}">'
            f'<span class="igtype">{label}</span></a></li>')
    return (f'{START}\n  <div class="igfeed" aria-labelledby="t-ig">\n'
            f'   <div class="ighead"><h3 id="t-ig">{IG_SVG}인스타그램 최신 게시물</h3>'
            f'<a href="{PROFILE}" target="_blank" rel="noopener">@firstyoupharm <span aria-hidden="true">↗</span></a></div>\n'
            f'   <ul class="iggrid">{"".join(lis)}</ul>\n  </div>\n  {END}')


def mode(token):
    m = os.environ.get('IG_API', '').strip().lower()
    if m in ('unified', 'instagram'):
        return m
    return 'instagram' if token.startswith('IG') else 'unified'


def media_url(token):
    fields = 'id,caption,media_type,media_url,thumbnail_url,permalink,timestamp'
    if mode(token) == 'instagram':
        q = urllib.parse.urlencode({'fields': fields, 'limit': COUNT, 'access_token': token})
        return f'{API_IG}/me/media?{q}'
    ig_id = os.environ.get('IG_USER_ID', '').strip()
    if not ig_id:
        q = urllib.parse.urlencode({'fields': 'id,username', 'access_token': token})
        accts = get_json(f'{API_FB}/me/assigned_instagram_accounts?{q}').get('data', [])
        if not accts:
            raise SystemExit('토큰에 연결된 인스타 계정이 없습니다.')
        pick = next((a for a in accts if a.get('username') == 'firstyoupharm'), accts[0])
        ig_id = pick['id']
    q = urllib.parse.urlencode({'fields': fields, 'limit': COUNT, 'access_token': token})
    return f'{API_FB}/{ig_id}/media?{q}'


def fetch(token):
    data = get_json(media_url(token)).get('data', [])[:COUNT]
    if not data:
        raise SystemExit('게시물을 받지 못했습니다. 갤러리를 바꾸지 않습니다.')
    IMG_DIR.mkdir(parents=True, exist_ok=True)
    items = []
    for m in data:
        src = m.get('thumbnail_url') if m.get('media_type') == 'VIDEO' else m.get('media_url')
        if not src or not m.get('permalink'):
            continue
        out = IMG_DIR / f'{m["id"]}.webp'
        if not out.exists():
            save_thumb(get_bytes(src), out)
        items.append({'id': m['id'], 'permalink': m['permalink'], 'media_type': m.get('media_type', ''),
                      'alt': alt_text(m.get('caption'))})
    keep = {f'{it["id"]}.webp' for it in items}
    for f in IMG_DIR.glob('*.webp'):
        if f.name not in keep:
            f.unlink()
    write_index(render(items))
    print(f'게시물 {len(items)}개 반영')


def write_index(block):
    s = INDEX.read_text(encoding='utf-8')
    i, j = s.find(START), s.find(END)
    if i < 0 or j < 0:
        raise SystemExit('index.html 에 IG 마커가 없습니다.')
    new = s[:i] + block + s[j + len(END):]
    if new != s:
        INDEX.write_text(new, encoding='utf-8')


def refresh(token, out_path):
    if mode(token) != 'instagram':
        print('통합 로그인 토큰은 이 방식으로 연장하지 않습니다. 건너뜁니다.')
        return
    q = urllib.parse.urlencode({'grant_type': 'ig_refresh_token', 'access_token': token})
    try:
        r = get_json(f'{API_IG}/refresh_access_token?{q}')
    except SystemExit as e:  # 갱신 실패는 경고만 하고 다음 주에 다시 시도
        print(f'::warning::토큰 갱신 실패: {e}')
        return
    new = r.get('access_token')
    if not new:
        print('::warning::토큰 갱신 응답에 토큰이 없습니다.')
        return
    print(f'::add-mask::{new}')
    Path(out_path).write_text(new, encoding='utf-8')
    print(f'토큰 갱신 완료 (남은 기간 {int(r.get("expires_in", 0)) // 86400}일)')


if __name__ == '__main__':
    token = os.environ.get('IG_TOKEN', '').strip()
    if not token:
        print('IG_TOKEN 이 아직 없습니다. 건너뜁니다.')
        sys.exit(0)
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'fetch'
    if cmd == 'refresh':
        refresh(token, sys.argv[2] if len(sys.argv) > 2 else '/tmp/ig_token')
    else:
        fetch(token)
