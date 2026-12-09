# coding=utf-8
# TVBox Python Spider: Thumbzilla (www.thumbzilla.com)
# Converted from i短剧 plugin hp-thumbzilla (mediaDefinitions -> /media/mp4/?s= 接口)
import re, html, json, requests, urllib.parse
from base.spider import Spider

BASE = "https://www.thumbzilla.com"

class Spider(Spider):
    def getName(self): return "Thumbzilla"
    def init(self, extend=""):
        self.ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36"
        self.session = requests.Session()
        self.headers = {"User-Agent": self.ua, "Referer": BASE + "/"}
    def _get(self, url):
        for _ in range(3):
            try:
                r = self.session.get(url, headers=self.headers, timeout=20, verify=False)
                r.encoding = "utf-8"
                if r.status_code == 200 and r.text:
                    return r.text
            except Exception:
                pass
        return ""
    def _txt(self, s):
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html.unescape(s or ""))).strip()
    def _list(self, text):
        out, seen = [], set()
        for card in re.findall(r'<article[^>]*class="[^"]*video-box[^"]*"[^>]*>([\s\S]*?)</article>', text):
            m = re.search(r'href="[^"]*/watch/(\d+)/"', card)
            if not m or m.group(1) in seen: continue
            tm = re.search(r'class="[^"]*video-title-text[^"]*"[^>]*>([\s\S]*?)</a>', card) \
                or re.search(r'\balt="([^"]+)"', card)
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
        return {"class": [{"type_id": "popular", "type_name": "热门"}],
                "list": self._list(self._get(BASE + "/most_viewed/")), "filters": {}}
    def homeVideoContent(self):
        return {"list": self._list(self._get(BASE + "/most_viewed/"))}
    def categoryContent(self, cid, pg, filter, ext):
        pg = int(pg or 1)
        url = BASE + "/most_viewed/" + (f"?page={pg}" if pg > 1 else "")
        return {"page": pg, "pagecount": 9999, "limit": 60, "total": 999999,
                "list": self._list(self._get(url))}
    def detailContent(self, ids):
        vid = str(ids[0]).split("|")[0]
        text = self._get(f"{BASE}/watch/{vid}/")
        tm = re.search(r'property="og:title"[^>]*content="([^"]+)"', text)
        om = re.search(r'property="og:image"[^>]*content="([^"]+)"', text)
        name = html.unescape(tm.group(1)).strip() if tm else vid
        return {"list": [{"vod_id": vid, "vod_name": name,
                          "vod_pic": html.unescape(om.group(1)) if om else "",
                          "vod_content": name, "vod_play_from": "Thumbzilla",
                          "vod_play_url": "正片$" + vid}]}
    def searchContentPage(self, key, quick, pg):
        pg = int(pg or 1)
        url = BASE + "/search/?query=" + urllib.parse.quote(key) \
            + (f"&page={pg}" if pg > 1 else "")
        return {"list": self._list(self._get(url)), "page": pg,
                "pagecount": 9999, "limit": 60, "total": 999999}
    def searchContent(self, key, quick, pg="1"):
        return self.searchContentPage(key, quick, pg)
    def playerContent(self, flag, id, vipFlags):
        vid = str(id).split("|")[0]
        page = f"{BASE}/watch/{vid}/"
        text = self._get(page)
        endpoint = ""
        for raw in re.findall(r'mediaDefinitions?"?\s*:\s*(\[.*?\])', text, re.S):
            try:
                entries = json.loads(raw)
            except Exception:
                continue
            for e in entries:
                if not isinstance(e, dict) or e.get("format") != "mp4": continue
                u = html.unescape(str(e.get("videoUrl") or "")).replace("\\/", "/")
                if u.startswith("//"): u = "https:" + u
                if u.startswith("/"): u = BASE + u
                if "/media/mp4/" in u and "s=" in u:
                    endpoint = u; break
            if endpoint: break
        urls = []
        if endpoint:
            rows = []
            for _ in range(3):
                try:
                    r = self.session.get(endpoint, headers=dict(self.headers, Referer=page),
                                         timeout=20, verify=False)
                    rows = r.json()
                    break
                except Exception:
                    rows = []
            try:
                for e in rows:
                    if not isinstance(e, dict) or e.get("format") != "mp4": continue
                    u = html.unescape(str(e.get("videoUrl") or "")).replace("\\/", "/")
                    if u.startswith("//"): u = "https:" + u
                    q = int(e.get("quality") or 0)
                    if u.startswith("https://") and 0 < q <= 4320:
                        urls.append((q, u))
            except Exception:
                pass
        if urls:
            urls.sort(key=lambda x: -x[0])
            return {"parse": 0, "playUrl": "", "url": urls[0][1],
                    "header": {"User-Agent": self.ua, "Referer": page}}
        return {"parse": 1, "playUrl": "", "url": page,
                "header": {"User-Agent": self.ua, "Referer": BASE + "/"}}
