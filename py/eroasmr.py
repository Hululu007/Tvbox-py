# coding=utf-8
# TVBox Python Spider: EroASMR (eroasmr.com, WordPress viem_video)
# Converted from i短剧 plugin hp-eroasmr
import re, html, requests, urllib.parse
from base.spider import Spider

BASE = "https://eroasmr.com"

class Spider(Spider):
    def getName(self): return "EroASMR"
    def init(self, extend=""):
        self.ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36"
        self.session = requests.Session()
        self.headers = {"User-Agent": self.ua, "Referer": BASE + "/"}
    def _get(self, url):
        try:
            r = self.session.get(url, headers=self.headers, timeout=20, verify=False)
            r.encoding = "utf-8"
            return r.text if r.status_code == 200 else ""
        except Exception:
            return ""
    def _txt(self, s):
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html.unescape(s or ""))).strip()
    def _list(self, text):
        out, seen = [], set()
        for card in re.findall(r'<article[^>]*class="[^"]*viem_video[^"]*"[^>]*>([\s\S]*?)</article>', text):
            m = re.search(r'href="[^"]*/video/([a-z0-9][a-z0-9-]*)/?"', card)
            if not m or m.group(1) in seen: continue
            tm = re.search(r'class="[^"]*post-title[^"]*"[^>]*>\s*<a[^>]*>([\s\S]*?)</a>', card) \
                or re.search(r'\btitle="([^"]+)"', card)
            title = self._txt(tm.group(1)) if tm else ""
            if not title: continue
            cm = re.search(r'<img[^>]*(?:data-src|src)="([^"]+)"', card)
            dm = re.search(r'class="[^"]*video-duration[^"]*"[^>]*>([^<]+)<', card)
            seen.add(m.group(1))
            out.append({"vod_id": m.group(1), "vod_name": title,
                        "vod_pic": html.unescape(cm.group(1)) if cm else "",
                        "vod_remarks": self._txt(dm.group(1)) if dm else ""})
        return out
    def homeContent(self, filter):
        text = self._get(BASE + "/?post_type=viem_video&paged=1")
        cats = [{"type_id": "", "type_name": "最新"}]
        seen = set()
        for slug, name in re.findall(r'href="[^"]*/video-category/([a-z0-9-]+)/"[^>]*>([\s\S]*?)</a>', text):
            name = self._txt(name)
            if slug in seen or not name: continue
            seen.add(slug)
            cats.append({"type_id": slug, "type_name": name})
        return {"class": cats, "list": self._list(text), "filters": {}}
    def homeVideoContent(self):
        return {"list": self._list(self._get(BASE + "/?post_type=viem_video&paged=1"))}
    def categoryContent(self, cid, pg, filter, ext):
        pg = int(pg or 1)
        url = f"{BASE}/video-category/{cid}/?paged={pg}" if cid \
            else f"{BASE}/?post_type=viem_video&paged={pg}"
        return {"page": pg, "pagecount": 9999, "limit": 60, "total": 999999,
                "list": self._list(self._get(url))}
    def detailContent(self, ids):
        vid = str(ids[0]).split("|")[0]
        text = self._get(f"{BASE}/video/{vid}/")
        tm = re.search(r'property="og:title"[^>]*content="([^"]+)"', text)
        om = re.search(r'property="og:image"[^>]*content="([^"]+)"', text)
        dm = re.search(r'property="og:description"[^>]*content="([^"]+)"', text)
        name = html.unescape(tm.group(1)).strip() if tm else vid
        return {"list": [{"vod_id": vid, "vod_name": name,
                          "vod_pic": html.unescape(om.group(1)) if om else "",
                          "vod_content": html.unescape(dm.group(1)) if dm else name,
                          "vod_play_from": "EroASMR", "vod_play_url": "正片$" + vid}]}
    def searchContentPage(self, key, quick, pg):
        pg = int(pg or 1)
        url = BASE + "/?s=" + urllib.parse.quote(key) + f"&paged={pg}"
        return {"list": self._list(self._get(url)), "page": pg,
                "pagecount": 9999, "limit": 60, "total": 999999}
    def searchContent(self, key, quick, pg="1"):
        return self.searchContentPage(key, quick, pg)
    def playerContent(self, flag, id, vipFlags):
        vid = str(id).split("|")[0]
        page = f"{BASE}/video/{vid}/"
        text = self._get(page)
        m = re.search(r'<video[^>]*>\s*<source[^>]+src="([^"]+)"', text) \
            or re.search(r'<video[^>]+src="([^"]+)"', text) \
            or re.search(r'<source[^>]+src="([^"]+\.mp4[^"]*)"', text)
        url = html.unescape(m.group(1)).replace("\\/", "/") if m else ""
        if url.startswith("//"): url = "https:" + url
        if url.startswith("/"): url = BASE + url
        ok = url.startswith("https://") and ".mp4" in url
        return {"parse": 0 if ok else 1, "playUrl": "",
                "url": url if ok else page,
                "header": {"User-Agent": self.ua, "Referer": page}}
