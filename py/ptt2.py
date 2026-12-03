# -*- coding: utf-8 -*-
import re
import sys
import time
import gzip
import urllib.request
import urllib.parse
import urllib.error
import http.cookiejar

sys.path.append('..')
try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider:
        def __init__(self):
            pass


class Spider(BaseSpider):
    def getName(self):
        return 'ptt2'

    def init(self, extend=''):
        self.host = 'https://ptt2.my'
        self.ua = ('Mozilla/5.0 (Linux; Android 13; Redmi K70) '
                   'AppleWebKit/537.36 (KHTML, like Gecko) '
                   'Chrome/120.0 Mobile Safari/537.36')
        self.headers = {'User-Agent': self.ua, 'Referer': self.host + '/'}
        self.cj = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.cj))
        self.classes_cache = None
        self.sections = [
            ('1', '电影'), ('2', '综艺'), ('3', '电视剧'),
            ('4', '动漫'), ('53', '体育'), ('66', '短剧'),
        ]

    # ---------- 基础工具 ----------
    def _unescape(self, s):
        if not s:
            return ''
        s = (s.replace('&amp;', '&').replace('&lt;', '<').replace('&gt;', '>')
             .replace('&quot;', '"').replace('&#039;', "'").replace('&apos;', "'")
             .replace('&nbsp;', ' '))
        return re.sub(r'&#(\d+);', lambda m: chr(int(m.group(1))), s)

    def _clean(self, s):
        s = self._unescape(s or '')
        s = re.sub(r'<[^>]+>', '', s)
        return re.sub(r'\s+', ' ', s).strip()

    def fetch(self, url, retry=3):
        # 站点偶发返回「站点维护中」过场页，重试几次再放弃
        last = ''
        for i in range(max(1, retry)):
            try:
                req = urllib.request.Request(url, headers=self.headers)
                with self.opener.open(req, timeout=20) as r:
                    data = r.read()
                if data[:2] == b'\x1f\x8b':
                    data = gzip.decompress(data)
                text = data.decode('utf-8', 'ignore')
                if '站点维护中' in text:
                    last = ''
                    time.sleep(1.2)
                    continue
                return text
            except Exception:
                time.sleep(0.8)
        return last

    def _parse_cards(self, html):
        videos = []
        seen = set()
        pat = re.compile(
            r'<a class="visited" href="/(\d+)">\s*<img class="card-img-top[^"]*" '
            r'src="([^"]+)" alt="([^"]*)"')
        for m in pat.finditer(html or ''):
            vid, pic, name = m.group(1), m.group(2), m.group(3)
            if vid in seen:
                continue
            seen.add(vid)
            tail = html[m.end():m.end() + 800]
            rm = re.search(r'badge badge-success">([^<]+)</span>', tail)
            ym = re.search(r'badge badge-dark">([^<]+)</span>', tail)
            remarks = self._clean(rm.group(1)) if rm else ''
            if not remarks and ym:
                remarks = self._clean(ym.group(1))
            videos.append({
                'vod_id': vid,
                'vod_name': self._clean(name),
                'vod_pic': self._unescape(pic),
                'vod_remarks': remarks,
            })
        return videos

    # ---------- 接口 ----------
    def homeContent(self, filter):
        result = {'class': self._classes()}
        html = self.fetch(self.host + '/p/1')
        result['list'] = self._parse_cards(html)
        return result

    def homeVideoContent(self):
        html = self.fetch(self.host + '/p/1')
        return {'list': self._parse_cards(html)}

    def _classes(self):
        if self.classes_cache is not None:
            return self.classes_cache
        classes = []
        for sid, sname in self.sections:
            classes.append({'type_id': '/p/' + sid, 'type_name': sname})
            html = self.fetch(self.host + '/p/' + sid)
            subs = []
            seen = set()
            for m in re.finditer(
                    r'href="(/p/%s/c/\d+)"[^>]*>([^<]+)</a>' % sid, html or ''):
                if m.group(1) in seen:
                    continue
                seen.add(m.group(1))
                sub = self._clean(m.group(2))
                if sub:
                    subs.append({'type_id': m.group(1),
                                 'type_name': sname + '·' + sub})
            classes.extend(subs)
        self.classes_cache = classes
        return classes

    def categoryContent(self, tid, pg, filter, extend):
        pg = int(pg)
        url = '%s%s?page=%d' % (self.host, tid, pg)
        videos = self._parse_cards(self.fetch(url))
        pagecount = pg + 1 if len(videos) >= 48 else pg
        return {
            'list': videos,
            'page': pg,
            'pagecount': pagecount,
            'limit': 48,
            'total': pagecount * 48,
        }

    def searchContent(self, key, quick, pg='1'):
        try:
            pg = int(pg)
        except Exception:
            pg = 1
        if pg <= 1:
            url = self.host + '/node/search?title=' + urllib.parse.quote(key)
        else:
            url = '%s/q/%s?page=%d' % (self.host, urllib.parse.quote(key), pg)
        videos = self._parse_cards(self.fetch(url))
        pagecount = pg + 1 if len(videos) >= 24 else pg
        return {
            'list': videos,
            'page': pg,
            'pagecount': pagecount,
            'limit': 24,
            'total': pagecount * 24,
        }

    def detailContent(self, ids):
        vid = str(ids[0])
        html = self.fetch(self.host + '/' + vid)
        if not html:
            return {'list': []}
        tm = re.search(r'og:title" content="([^"]+)"', html)
        name = self._clean(tm.group(1)) if tm else ''
        name = re.sub(r'\s*-\s*线上看.*$', '', name)
        name = re.sub(r'\s*:\s*第\d+集.*$', '', name)
        pm = re.search(r'og:image" content="([^"]+)"', html)
        pic = self._unescape(pm.group(1)) if pm else ''

        # 线路：指向 /{id}/1/{线路} 且文字非数字的链接
        lines = []
        seen_line = set()
        # 集数：当前线路下 /{id}/{n}/{线路} 的数字链接
        eps_by_line = {}
        anchor = re.compile(
            r'<a[^>]+href="/%s/(\d+)/(\d+)"[^>]*>([^<]*)</a>' % re.escape(vid))
        for m in anchor.finditer(html):
            ep_no, line_id, text = m.group(1), m.group(2), self._clean(m.group(3))
            if text and not text.isdigit():
                if ep_no == '1' and line_id not in seen_line:
                    seen_line.add(line_id)
                    lines.append((line_id, text))
            elif text.isdigit():
                eps_by_line.setdefault(line_id, set()).add(int(text))
        max_ep = 1
        for s in eps_by_line.values():
            if s:
                max_ep = max(max_ep, max(s))

        froms, urls = [], []
        if lines:
            for line_id, line_name in lines:
                froms.append(line_name)
                eps = []
                for n in range(1, max_ep + 1):
                    ename = '第%d集' % n if max_ep > 1 else '正片'
                    eps.append('%s$%s/%s/%d/%s' % (ename, self.host, vid, n, line_id))
                urls.append('#'.join(eps))
        else:
            # 兜底：详情页本身带播放器时直接用本页
            if '<source src=' in html or '.m3u8' in html:
                froms.append('默认')
                urls.append('正片$%s/%s' % (self.host, vid))
        vod = {
            'vod_id': vid,
            'vod_name': name,
            'vod_pic': pic,
            'vod_play_from': '$$$'.join(froms),
            'vod_play_url': '$$$'.join(urls),
        }
        return {'list': [vod]}

    def playerContent(self, flag, id, vipFlags):
        html = self.fetch(id)
        url = ''
        if html:
            m = re.search(r'<source src="([^"]+)"', html)
            if m:
                url = self._unescape(m.group(1))
            else:
                m = re.search(r'(https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*)', html)
                if m:
                    url = self._unescape(m.group(1))
        if url:
            return {'parse': 0, 'jx': 0, 'url': url,
                    'header': {'User-Agent': self.ua, 'Referer': self.host + '/'}}
        return {'parse': 1, 'jx': 1, 'url': id,
                'header': {'User-Agent': self.ua, 'Referer': self.host + '/'}}
