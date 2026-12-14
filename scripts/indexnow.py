"""퍼스트유팜 홈페이지 IndexNow 알림.

바뀐 페이지 주소를 IndexNow(api.indexnow.org)에 한 번 보낸다.
IndexNow 참여 검색엔진(빙·네이버 등)이 같은 알림을 나눠 받는다. 구글은 참여하지 않는다.
  python scripts/indexnow.py changed <before_sha> <after_sha>   # push 때: 바뀐 HTML만
  python scripts/indexnow.py all                                  # 수동 실행: sitemap.xml 전체
sitemap.xml 에 있는 주소만 보낸다(noindex 페이지는 사이트맵에 없으므로 빠진다).
"""
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOST = 'firstyoupharm.com'
SITE = f'https://{HOST}'
KEY = 'a10813ea436825491d65b96c35c7b2f4'
KEY_URL = f'{SITE}/{KEY}.txt'
ENDPOINT = 'https://api.indexnow.org/indexnow'
UA = {'User-Agent': 'firstyoupharm-indexnow/1.0'}


def sitemap_urls():
    text = (ROOT / 'sitemap.xml').read_text(encoding='utf-8')
    return re.findall(r'<loc>\s*([^<\s]+)\s*</loc>', text)


def path_to_url(path):
    """index.html -> /, cso/compliance/index.html -> /cso/compliance/"""
    if not path.endswith('.html'):
        return None
    if path == 'index.html':
        return f'{SITE}/'
    if path.endswith('/index.html'):
        return f'{SITE}/{path[:-len("index.html")]}'
    return f'{SITE}/{path}'


def changed_urls(before, after):
    if not before or set(before) == {'0'}:
        files = subprocess.run(['git', 'show', '--name-only', '--pretty=format:', after],
                               capture_output=True, text=True, check=True).stdout.split()
    else:
        files = subprocess.run(['git', 'diff', '--name-only', before, after],
                               capture_output=True, text=True, check=True).stdout.split()
    allowed = set(sitemap_urls())
    urls = []
    for f in files:
        u = path_to_url(f)
        if u and u in allowed and u not in urls:
            urls.append(u)
    return urls


def fetch(url):
    req = urllib.request.Request(f'{url}?t={int(time.time())}', headers=UA)
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.status, r.read().decode('utf-8', 'replace').strip()


def wait_key_live(tries=12, gap=15):
    """GitHub Pages 배포가 끝나 키 파일이 보일 때까지 기다린다."""
    for i in range(tries):
        try:
            status, body = fetch(KEY_URL)
            if status == 200 and body == KEY:
                return True
        except urllib.error.URLError:
            pass
        time.sleep(gap)
    return False


def submit(urls):
    body = json.dumps({'host': HOST, 'key': KEY, 'keyLocation': KEY_URL, 'urlList': urls}).encode()
    req = urllib.request.Request(ENDPOINT, data=body, method='POST',
                                 headers={**UA, 'Content-Type': 'application/json; charset=utf-8'})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else 'all'
    if mode == 'changed':
        urls = changed_urls(sys.argv[2], sys.argv[3])
    else:
        urls = sitemap_urls()
    if not urls:
        print('보낼 주소 없음 (바뀐 공개 페이지가 없습니다)')
        return 0
    print('보낼 주소:', *urls, sep='\n  ')
    # 새 내용이 실제 사이트에 올라간 뒤에 알린다
    time.sleep(60)
    if not wait_key_live():
        print(f'키 파일이 아직 안 보입니다: {KEY_URL}')
        return 1
    status = submit(urls)
    meaning = {200: '접수됨', 202: '접수됨(키 확인 중)', 400: '형식 오류', 403: '키 불일치',
               422: '주소가 이 사이트 것이 아님', 429: '너무 자주 보냄'}.get(status, '기타')
    print(f'IndexNow 응답 {status} - {meaning}')
    return 0 if status in (200, 202) else 1


if __name__ == '__main__':
    sys.exit(main())
