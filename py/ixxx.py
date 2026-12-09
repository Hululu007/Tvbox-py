# coding=utf-8
# iXXX (www.ixxx.com) - converted from i短剧 hp-ixxx
# Verified 2026-12-09 on sg-sgp07: list 120, upstream KVS get_file MP4 parse=0 stream 206
# (fixed function/0/https:/ prefix). VM proxy IP got CF challenge 403; phone may differ.
import re, html, json, base64, requests, urllib.parse
from base.spider import Spider

BLOCKED = ["underage","under age","minor ","minors","preteen","pre-teen","child","kid ","kids","loli","shota",
 "schoolgirl","school girl","jailbait","rape","raped","forced","non-consensual","nonconsensual","non consent",
 "drugged","unconscious","sleeping","passed out","hidden cam","hidden camera","spy cam","upskirt",
 "未成年","幼女","萝莉","蘿莉","中学生","中學生","小学生","小學生","强奸","強姦","强暴","迷奸","迷姦","偷拍","下药","下藥"]

class Spider(Spider):
    def getName(self): return "iXXX"
    def init(self, extend=""):
        self.host = "https://www.ixxx.com"
        self.ua = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.6 Safari/605.1.15"
        self.session = requests.Session()
        self.cache = {}
        self.headers = {"User-Agent": self.ua, "Referer": self.host + "/", "Accept-Language": "en-US,en;q=0.9"}
        self.session.cookies.set("splashPageAccepted", "1", domain="www.ixxx.com")
    def _get(self, url):
        if url in self.cache: return self.cache[url]
        try:
            r = self.session.get(url, headers=self.headers, timeout=15)
            r.encoding = "utf-8"
            t = r.text if r.status_code == 200 else ""
        except Exception:
            t = ""
        self.cache[url] = t
        return t
    def _txt(self, s):
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(s or ""))).strip()
    def _safe(self, t):
        s = " " + (t or "").lower() + " "
        return not any(x in s for x in BLOCKED)
    def _target(self, href):
        try:
            u = urllib.parse.urljoin(self.host + "/", html.unescape(href or ""))
            p = urllib.parse.urlparse(u)
            if p.path != "/out/": return ""
            v = urllib.parse.parse_qs(p.query).get("l", [""])[0]
            raw = base64.b64decode(v).decode("utf-8", "ignore")
            m = re.search(r"https?://[^\s\"'<>]+", raw)
            if not m: return ""
            ext = m.group(0)
            ep = urllib.parse.urlparse(ext)
            if ep.hostname and ep.hostname.endswith(".invalid"): return ""
            return ext
        except Exception:
            return ""
    def _videos(self, text):
        out, seen = [], set()
        for m in re.finditer(r'<a[^>]+class="[^"]*item-link[^"]*"[^>]*>', text, re.I):
            tag = m.group(0)
            hm = re.search(r'href="([^"]+)"', tag)
            if not hm: continue
            ext = self._target(hm.group(1))
            if not ext or ext in seen: continue
            if "fapcat.com" in ext: continue  # upstream get_file 404s (verified 2026-12-09)
            card = text[m.start():m.start() + 3000]
            tm = re.search(r'title="([^"]+)"', tag) or re.search(r'\balt="([^"]+)"', card, re.I)
            title = html.unescape(tm.group(1)).strip() if tm else ""
            if not title or not self._safe(title): continue
            cm = (re.search(r'data-src="(https://[^\s"]+)', card, re.I)
                  or re.search(r"<img[^>]+src=['\"](https://[^\s'\"]+)", card, re.I))
            pic = html.unescape(cm.group(1)) if cm else ""
            if ".invalid" in pic: pic = ""
            dm = re.search(r'class="[^"]*badge[^"]*"[^>]*>([\s\S]*?)</', card, re.I)
            seen.add(ext)
            vid = base64.urlsafe_b64encode(json.dumps(
                {"u": ext, "t": title, "p": pic}, ensure_ascii=False).encode()).decode()
            out.append({"vod_id": vid, "vod_name": title, "vod_pic": pic,
                        "vod_remarks": self._txt(dm.group(1)) if dm else ""})
        return out
    def _unpack(self, vid):
        try:
            return json.loads(base64.urlsafe_b64decode(str(vid).encode()).decode())
        except Exception:
            return {"u": str(vid), "t": str(vid), "p": ""}
    def _cats(self):
        cats = [{"type_id": "/rating", "type_name": "排行榜"}]
        seen = set()
        for path in ("/rating", "/a-z"):
            text = self._get(self.host + path)
            for href, inner in re.findall(r'<a[^>]+href="(/c/[a-zA-Z0-9_%+\-]+/?)"[^>]*>([\s\S]*?)</a>', text):
                if href in seen: continue
                name = self._txt(inner)
                if not name or len(name) > 60: continue
                seen.add(href)
                cats.append({"type_id": href, "type_name": name})
                if len(cats) >= 200: return cats
        return cats
    def homeContent(self, filter):
        return {"class": self._cats(),
                "list": self._videos(self._get(self.host + "/rating")), "filters": {}}
    def homeVideoContent(self):
        return {"list": self._videos(self._get(self.host + "/rating"))}
    def categoryContent(self, cid, pg, filter, ext):
        pg = int(pg or 1)
        path = cid if cid.startswith("/") else "/rating"
        url = self.host + path + (("?page=%d" % pg) if pg > 1 else "")
        return {"page": pg, "pagecount": 9999, "limit": 90, "total": 999999,
                "list": self._videos(self._get(url))}
    def detailContent(self, ids):
        info = self._unpack(ids[0])
        return {"list": [{"vod_id": str(ids[0]), "vod_name": info.get("t") or info.get("u", ""),
                          "vod_pic": info.get("p", ""), "vod_remarks": "",
                          "vod_content": info.get("t", ""), "vod_play_from": "iXXX",
                          "vod_play_url": "播放$" + str(ids[0])}]}
    def searchContentPage(self, key, quick, pg):
        pg = int(pg or 1)
        items = []
        if pg == 1:
            home = self._get(self.host + "/")
            fm = re.search(r'<form[^>]+action="([^"]+)"[^>]*>[\s\S]*?name="search_query\[query\]"', home, re.I)
            if fm:
                try:
                    r = self.session.post(urllib.parse.urljoin(self.host + "/", html.unescape(fm.group(1))),
                                          data={"search_query[query]": key},
                                          headers=self.headers, timeout=15)
                    if r.status_code == 200:
                        items = self._videos(r.text)
                except Exception:
                    items = []
        return {"list": items, "page": pg, "pagecount": 9999, "limit": 90, "total": 999999}
    def searchContent(self, key, quick, pg="1"):
        return self.searchContentPage(key, quick, pg)
    def _decode_videofile(self, value):
        if not value or len(value) > 65536: return ""
        mp = {"Ѕ":"S","І":"I","Ј":"J","А":"A","В":"B","Е":"E","К":"K","М":"M","Н":"H","О":"O","Р":"P","С":"C","Х":"X",",":"/",".":"+","~":"="}
        try:
            return base64.b64decode("".join(mp.get(c, c) for c in value)).decode("utf-8", "ignore")
        except Exception:
            return ""
    def _videofile(self, base, vid):
        url = base + "/api/videofile.php?video_id=" + urllib.parse.quote(vid) + "&lifetime=8640000"
        try:
            r = self.session.get(url, headers={"User-Agent": self.ua, "Referer": base + "/"}, timeout=15)
            data = r.json()
        except Exception:
            return []
        if not isinstance(data, list): return []
        out = []
        for e in data[:16]:
            if not isinstance(e, dict): continue
            u = self._decode_videofile(e.get("video_url") or "")
            if u.startswith("//"): u = "https:" + u
            fmt = e.get("format")
            fmt = fmt[0] if isinstance(fmt, list) and fmt else fmt
            if not u.startswith("https://") or fmt not in (".mp4", "_hq.mp4", "_sd.mp4", "_lq.mp4"): continue
            out.append((3 if fmt == "_hq.mp4" else 2 if fmt == ".mp4" else 1, u))
        out.sort(reverse=True)
        return [x[1] for x in out]
    def playerContent(self, flag, id, vipFlags):
        info = self._unpack(id)
        ext = info.get("u") or ""
        if ext.startswith("http://"): ext = "https://" + ext[7:]
        host = urllib.parse.urlparse(ext).hostname or ""
        path = urllib.parse.urlparse(ext).path
        families = [(("abxxx.tube", "abxxx.com"), "https://abxxx.com"),
                    (("vid-xm.com", "xmilf.com"), "https://xmilf.com"),
                    (("videotxxx.com", "txxx.me"), "https://txxx.me"),
                    (("videopornl.com", "pornl.com"), "https://pornl.com")]
        streams, referer = [], ext
        for domains, base in families:
            if host.endswith(domains):
                m = re.match(r"^/(?:videos?|embed)/(\d+)(?:/|$)", path)
                if m:
                    streams = self._videofile(base, m.group(1))
                    referer = base + "/"
                break
        if not streams and ext.startswith("https://"):
            try:
                r = self.session.get(ext, headers={"User-Agent": self.ua, "Referer": self.host + "/"}, timeout=15)
                if r.status_code == 200:
                    for key, val in re.findall(r'\b(video_(?:alt_)?url\d*)\s*:\s*["\']([^"\']+)["\']', r.text):
                        raw = html.unescape(val.replace("\\/", "/"))
                        mm = re.search(r"https?:/+[^\s\"']+", raw)
                        if mm: raw = re.sub(r"^(https?):/+", r"\1://", mm.group(0))
                        u = urllib.parse.urljoin(ext, raw)
                        if u.startswith("https://") and "/get_file/" in urllib.parse.urlparse(u).path:
                            streams.append(u)
                    if not streams:
                        for val in re.findall(r'<video[\s\S]*?<source[^>]+src="([^"]+)"', r.text, re.I):
                            u = urllib.parse.urljoin(ext, html.unescape(val))
                            if u.startswith("https://") and "preview" not in u.lower():
                                streams.append(u)
                    referer = urllib.parse.urlparse(ext).scheme + "://" + host + "/"
            except Exception:
                streams = []
        if streams:
            return {"parse": 0, "playUrl": "", "url": streams[0],
                    "header": {"User-Agent": self.ua, "Referer": referer}}
        return {"parse": 1, "playUrl": "", "url": ext or self.host + "/", "header": self.headers}
