# coding=utf-8
# TubeSafari (tubesafari.com) - converted from i短剧 hp-tubesafari (聚合索引)
# List: /api?method=search&query=kw&sort=best&page=N-1 (html fragment), cat page1 /search/{slug}
# Play: /video?id= -> iframe#video2 upstream embed:
#   pornhub.com/embed -> flashvars mediaDefinitions hls / remote mp4 endpoint
#   xvideos.com/embedframe -> html5player.setVideoUrlHigh/Low
#   txxx.me / pornl.com family -> /api/videofile.php (encoded video_url)
#   xhamster family -> window.initials xplayerSettings.sources (decipherXh)
#   other upstream -> parse=1 sniffing on embed page (no guessed URLs)
import re, html, json, base64, requests, urllib.parse
from base.spider import Spider

BLOCKED = ["underage","under age","minor ","minors","preteen","pre-teen","child","kid ","kids","loli","shota",
 "schoolgirl","school girl","jailbait","rape","raped","forced","non-consensual","nonconsensual","non consent",
 "drugged","unconscious","sleeping","passed out","hidden cam","hidden camera","spy cam","upskirt",
 "未成年","幼女","萝莉","蘿莉","中学生","中學生","小学生","小學生","强奸","強姦","强暴","迷奸","迷姦","偷拍","下药","下藥"]

class Spider(Spider):
    def getName(self): return "TubeSafari"
    def init(self, extend=""):
        self.host = "https://tubesafari.com"
        self.ua = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.6 Safari/605.1.15"
        self.session = requests.Session()
        self.cache = {}
        self.headers = {"User-Agent": self.ua, "Referer": self.host + "/", "Accept-Language": "en-US,en;q=0.9"}
    def _get(self, url, referer=None):
        if url in self.cache: return self.cache[url]
        h = dict(self.headers)
        if referer: h["Referer"] = referer
        try:
            r = self.session.get(url, headers=h, timeout=15)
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
    def _videos(self, text):
        out, seen = [], set()
        for card in text.split('class="vid_li"')[1:]:
            card = card[:6000]
            m = re.search(r'href="/video\?id=([a-zA-Z0-9_-]+)"', card)
            if not m or m.group(1) in seen: continue
            tm = (re.search(r'class="video_title"[^>]*>\s*<a[^>]*>([\s\S]*?)</a>', card, re.I)
                  or re.search(r'<a[^>]+href="/video\?id=[^"]+"[^>]+title="([^"]+)"', card, re.I)
                  or re.search(r'\balt="([^"]+)"', card, re.I))
            title = self._txt(tm.group(1)) if tm else ""
            if not title or not self._safe(title): continue
            cm = (re.search(r'data-src="(https://[^\s"]+)', card, re.I)
                  or re.search(r"<img[^>]+src=['\"](https://[^\s'\"]+)", card, re.I))
            pic = html.unescape(cm.group(1)) if cm else ""
            if ".invalid" in pic: pic = ""
            dm = re.search(r'class="video_length"[^>]*>([\s\S]*?)</', card, re.I)
            seen.add(m.group(1))
            out.append({"vod_id": m.group(1), "vod_name": title, "vod_pic": pic,
                        "vod_remarks": self._txt(dm.group(1)) if dm else ""})
        return out
    def _api_list(self, query, pg):
        url = (self.host + "/api?method=search&query=" + urllib.parse.quote(query)
               + "&sort=best&page=" + str(max(0, pg - 1)))
        try:
            data = json.loads(self._get(url))
            return self._videos(data.get("html") or "")
        except Exception:
            return []
    def _cats(self):
        cats = [{"type_id": "", "type_name": "热门"}]
        seen = set()
        text = self._get(self.host + "/categories")
        for slug, inner in re.findall(r'<a[^>]+href="/search/([a-z0-9-]+)"[^>]*>([\s\S]*?)</a>', text, re.I):
            if slug in seen: continue
            name = self._txt(inner)
            if not name or len(name) > 40:
                name = slug.replace("-", " ").title()
            seen.add(slug)
            cats.append({"type_id": slug, "type_name": name})
            if len(cats) >= 80: break
        return cats
    def homeContent(self, filter):
        return {"class": self._cats(), "list": self._api_list("", 1), "filters": {}}
    def homeVideoContent(self):
        return {"list": self._api_list("", 1)}
    def categoryContent(self, cid, pg, filter, ext):
        pg = int(pg or 1)
        slug = (cid or "").strip("/")
        if slug and pg == 1:
            items = self._videos(self._get(self.host + "/search/" + slug))
            if not items:
                items = self._api_list(slug.replace("-", " "), 1)
        else:
            items = self._api_list(slug.replace("-", " "), pg)
        return {"page": pg, "pagecount": 9999, "limit": 90, "total": 999999, "list": items}
    def detailContent(self, ids):
        vid = str(ids[0])
        text = self._get(self.host + "/video?id=" + urllib.parse.quote(vid))
        tm = (re.search(r'property="og:title"[^>]*content="([^"]+)"', text, re.I)
              or re.search(r"<title>([\s\S]*?)</title>", text, re.I))
        om = re.search(r'property="og:image"[^>]*content="([^"]+)"', text, re.I)
        name = self._txt(tm.group(1)) if tm else vid
        name = re.sub(r"\s*[-|]\s*TubeSafari.*$", "", name, flags=re.I) or vid
        pic = html.unescape(om.group(1)) if om else ""
        return {"list": [{"vod_id": vid, "vod_name": name, "vod_pic": pic, "vod_remarks": "",
                          "vod_content": name, "vod_play_from": "TubeSafari",
                          "vod_play_url": "播放$" + vid}]}
    def searchContentPage(self, key, quick, pg):
        pg = int(pg or 1)
        if pg == 1:
            items = self._videos(self._get(self.host + "/search?query=" + urllib.parse.quote(key) + "&sort=best"))
            if not items:
                items = self._api_list(key, 1)
        else:
            items = self._api_list(key, pg)
        return {"list": items, "page": pg, "pagecount": 9999, "limit": 90, "total": 999999}
    def searchContent(self, key, quick, pg="1"):
        return self.searchContentPage(key, quick, pg)
    # ---- play ----
    def _balanced(self, marker, text, open_ch="[", close_ch="]"):
        i = text.find(marker)
        if i < 0: return None
        j = text.find(open_ch, i + len(marker))
        if j < 0: return None
        depth, quote, esc = 0, "", False
        for k in range(j, len(text)):
            c = text[k]
            if quote:
                if esc: esc = False
                elif c == "\\": esc = True
                elif c == quote: quote = ""
            elif c in "\"'": quote = c
            elif c == open_ch: depth += 1
            elif c == close_ch:
                depth -= 1
                if depth == 0: return text[j:k + 1]
        return None
    def _abs(self, u, base=""):
        u = html.unescape((u or "").replace("\\/", "/")).strip()
        if u.startswith("//"): u = "https:" + u
        elif u.startswith("/") and base: u = base.rstrip("/") + u
        return u if u.startswith("https://") else ""
    def _aylo(self, text, base, referer):
        raw = self._balanced('"mediaDefinitions"', text)
        if not raw: return []
        try: defs = json.loads(raw)
        except Exception: return []
        out, seen = [], set()
        def add(url, fmt, height):
            url = self._abs(url, base)
            if not url or "premium" in url or url in seen: return
            if ".m3u8" not in url and ".mp4" not in url: return
            seen.add(url)
            hls = 1 if (fmt == "hls" or ".m3u8" in url) else 0
            try: h = int(height or 0)
            except Exception: h = 0
            out.append((hls, h, url))
        for d in defs:
            if not isinstance(d, dict) or d.get("format") not in ("hls", "mp4"): continue
            u = self._abs(d.get("videoUrl"), base)
            if not u or "premium" in u: continue
            if not d.get("remote") and (".m3u8" in u or ".mp4" in u):
                add(u, d.get("format"), d.get("height") or d.get("quality")); continue
            try:
                r = self.session.get(u, headers={"User-Agent": self.ua, "Referer": referer,
                                                  "Accept": "application/json"}, timeout=15)
                rows = r.json()
                for row in (rows if isinstance(rows, list) else [rows]):
                    if isinstance(row, dict) and row.get("format") in ("hls", "mp4"):
                        add(row.get("videoUrl"), row.get("format"), row.get("height") or row.get("quality"))
            except Exception:
                continue
        out.sort(key=lambda x: (x[0], x[1]), reverse=True)
        return [x[2] for x in out]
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
            data = json.loads(self._get(url, referer=base + "/"))
        except Exception:
            return []
        if not isinstance(data, list): return []
        out = []
        for e in data[:16]:
            if not isinstance(e, dict): continue
            u = self._abs(self._decode_videofile(e.get("video_url") or ""), base)
            fmt = e.get("format")
            fmt = fmt[0] if isinstance(fmt, list) and fmt else fmt
            if not u or fmt not in (".mp4", "_hq.mp4", "_sd.mp4", "_lq.mp4"): continue
            rank = 3 if fmt == "_hq.mp4" else 2 if fmt == ".mp4" else 1
            out.append((rank, u))
        out.sort(reverse=True)
        return [x[1] for x in out]
    def _decipher_xh(self, value):
        if not value or len(value) > 16384: return ""
        def decode(hexs):
            if not re.fullmatch(r"[a-f0-9]{12,}", hexs, re.I) or len(hexs) % 2: return ""
            b = [int(hexs[i:i+2], 16) for i in range(0, len(hexs), 2)]
            algo = b[0]
            state = (b[1] | b[2] << 8 | b[3] << 16 | b[4] << 24) & 0xFFFFFFFF
            out = ""
            for byte in b[5:]:
                if algo == 1:
                    state = (state * 1664525 + 1013904223) & 0xFFFFFFFF; n = state
                elif algo == 2:
                    state ^= (state << 13) & 0xFFFFFFFF; state &= 0xFFFFFFFF
                    state ^= state >> 17; state ^= (state << 5) & 0xFFFFFFFF; state &= 0xFFFFFFFF; n = state
                elif algo == 3:
                    state = (state + 0x9e3779b9) & 0xFFFFFFFF; n = state
                    n ^= n >> 16; n = (n * 0x85ebca77) & 0xFFFFFFFF
                    n ^= n >> 13; n = (n * 0xc2b2ae3d) & 0xFFFFFFFF; n ^= n >> 16
                elif algo == 4:
                    state = (state + 0x6d2b79f5) & 0xFFFFFFFF; n = ((state << 7) | (state >> 25)) & 0xFFFFFFFF
                    n = (n + 0x9e3779b9) & 0xFFFFFFFF; n ^= n >> 11
                    n = (n * 0x27d4eb2d) & 0xFFFFFFFF; n ^= n >> 15
                elif algo == 5:
                    state ^= (state << 7) & 0xFFFFFFFF; state &= 0xFFFFFFFF
                    state ^= state >> 9; state ^= (state << 8) & 0xFFFFFFFF
                    state = (state + 0xa5a5a5a5) & 0xFFFFFFFF; n = state
                elif algo == 6:
                    state = (state * 0x2c9277b5 + 0xac564b05) & 0xFFFFFFFF
                    n = (state ^ (state >> 18)) >> (state >> 27 & 31)
                elif algo == 7:
                    state = (state + 0x9e3779b9) & 0xFFFFFFFF; n = state
                    n ^= (n << 5) & 0xFFFFFFFF; n &= 0xFFFFFFFF
                    n = (n * 0x7feb352d) & 0xFFFFFFFF; n ^= n >> 15
                    n = (n * 0x846ca68b) & 0xFFFFFFFF; n ^= n >> 16
                else:
                    return ""
                out += chr(byte ^ (n & 255))
            return out
        if re.fullmatch(r"[a-f0-9]+", value, re.I):
            return decode(value)
        try:
            p = urllib.parse.urlparse(value)
            parts = p.path.split("/")
            if len(parts) > 1 and re.fullmatch(r"[a-f0-9]{12,}", parts[1], re.I):
                dec = decode(parts[1])
                if not dec: return ""
                parts[1] = dec
                return urllib.parse.urlunparse(p._replace(path="/".join(parts)))
            return value
        except Exception:
            return ""
    def _xh(self, page_url):
        text = self._get(page_url)
        raw = self._balanced("window.initials", text, "{", "}")
        data = None
        if raw:
            try: data = json.loads(raw)
            except Exception: data = None
        sources = ((data or {}).get("xplayerSettings") or {}).get("sources") if data else None
        if not sources and data:
            canon = ((data.get("sharingComponent") or {}).get("shareLink") or "")
            if canon and re.match(r"^/videos/[^/]+$", urllib.parse.urlparse(canon).path):
                text = self._get(canon)
                raw = self._balanced("window.initials", text, "{", "}")
                if raw:
                    try: data = json.loads(raw)
                    except Exception: data = None
                sources = ((data or {}).get("xplayerSettings") or {}).get("sources") if data else None
        if not sources: return []
        out = []
        for e in ((sources.get("standard") or {}).get("h264") or []):
            if not isinstance(e, dict): continue
            try: q = int(re.sub(r"\D", "", str(e.get("quality") or "")) or 0)
            except Exception: q = 0
            for key in ("url", "fallback"):
                u = self._abs(self._decipher_xh(e.get(key) or ""))
                if u and u not in [x[2] for x in out]:
                    out.append((1 if ".m3u8" in u else 0, q, u))
        hls = (sources.get("hls") or {}).get("url")
        if hls:
            u = self._abs(self._decipher_xh(hls))
            if u: out.append((1, 0, u))
        hls_only = [x for x in out if x[0]]
        use = hls_only if hls_only else out
        use.sort(key=lambda x: (x[0], x[1]), reverse=True)
        return [x[2] for x in use]
    def playerContent(self, flag, id, vipFlags):
        vid = str(id)
        page = self.host + "/video?id=" + urllib.parse.quote(vid)
        embed = ""
        try:
            r = self.session.get(page, headers=self.headers, timeout=15, allow_redirects=False)
            if r.status_code in (301, 302, 303, 307, 308):
                embed = r.headers.get("Location") or ""
            elif r.status_code == 200:
                m = (re.search(r'<iframe[^>]+id="video2"[^>]+src="([^"]+)"', r.text, re.I)
                     or re.search(r'<iframe[^>]+src="([^"]+)"[^>]+allowfullscreen', r.text, re.I))
                embed = html.unescape(m.group(1)) if m else ""
        except Exception:
            embed = ""
        embed = self._abs(embed, self.host)
        if not embed:
            return {"parse": 1, "playUrl": "", "url": page, "header": self.headers}
        host = urllib.parse.urlparse(embed).hostname or ""
        path = urllib.parse.urlparse(embed).path
        streams, referer = [], embed
        try:
            if host.endswith("pornhub.com"):
                streams = self._aylo(self._get(embed, referer=self.host + "/"),
                                     "https://www.pornhub.com", "https://www.pornhub.com/")
                referer = "https://www.pornhub.com/"
            elif host.endswith("xvideos.com"):
                text = self._get(embed, referer=self.host + "/")
                for method in ("setVideoUrlHigh", "setVideoUrlLow"):
                    m = re.search(r"html5player\." + method + r"\(['\"]([^'\"]+)['\"]\)", text)
                    if m:
                        u = self._abs(m.group(1))
                        if u and u not in streams: streams.append(u)
            elif host.endswith(("videopornl.com", "pornl.com", "videotxxx.com", "txxx.me")):
                base = "https://pornl.com" if host.endswith(("videopornl.com", "pornl.com")) else "https://txxx.me"
                m = re.match(r"^/(?:embed|videos?)/(\d+)(?:/|$)", path)
                if m:
                    streams = self._videofile(base, m.group(1))
                    referer = base + "/"
            elif host.endswith(("xh.partners", "xh.video", "xhamster.com", "xhsocial.com")):
                streams = self._xh(embed)
        except Exception:
            streams = []
        if streams:
            h = {"User-Agent": self.ua, "Referer": referer}
            return {"parse": 0, "playUrl": "", "url": streams[0], "header": h}
        return {"parse": 1, "playUrl": "", "url": embed, "header": self.headers}
