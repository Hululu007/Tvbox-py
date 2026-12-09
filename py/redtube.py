# coding=utf-8
# TVBox Python Spider: RedTube (www.redtube.com)
# Converted from i短剧 plugin com.idj.bundled.redtube v1.0.0 (mediaDefinitions 解析)
import re, html, json, requests, urllib.parse
from base.spider import Spider

BASE = "https://www.redtube.com"
CATS = [("hot", "热门", "/hot"), ("viewed", "最多观看", "/mostviewed"), ("top", "高分", "/top")]

class Spider(Spider):
    def getName(self): return "RedTube"
    def init(self, extend=""):
        self.ua = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.6 Safari/605.1.15"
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
    def _list(self, text):
        out, seen = [], set()
        for chunk in text.split("video_block_wrapper")[1:]:
            card = chunk[:8000]
            idm = re.search(r'href="/(\d{5,})"', card)
            if not idm or idm.group(1) in seen: continue
            tm = re.search(r'title="([^"]+)"[^>]*video-title-text', card) \
                or re.search(r'class="[^"]*video-title-text[^"]*"[^>]*>([^<]+)', card) \
                or re.search(r'\balt="([^"]+)"', card)
            title = html.unescape(tm.group(1)).strip() if tm else ""
            if not title: continue
            cm = re.search(r'data-src="(https://[^\s"]+)', card) \
                or re.search(r'data-srcset="(https://[^\s"]+)', card)
            dm = re.search(r'tm_video_duration">\s*([0-9:]+)', card)
            seen.add(idm.group(1))
            out.append({"vod_id": idm.group(1), "vod_name": title,
                        "vod_pic": html.unescape(cm.group(1)) if cm else "",
                        "vod_remarks": dm.group(1) if dm else ""})
        return out
    def homeContent(self, filter):
        return {"class": [{"type_id": i, "type_name": n} for i, n, _ in CATS],
                "list": self._list(self._get(BASE + "/hot")), "filters": {}}
    def homeVideoContent(self):
        return {"list": self._list(self._get(BASE + "/hot"))}
    def categoryContent(self, cid, pg, filter, ext):
        pg = int(pg or 1)
        path = dict((i, p) for i, _, p in CATS).get(cid, "/hot")
        url = BASE + path + (f"?page={pg}" if pg > 1 else "")
        return {"page": pg, "pagecount": 9999, "limit": 60, "total": 999999,
                "list": self._list(self._get(url))}
    def detailContent(self, ids):
        vid = str(ids[0]).split("|")[0]
        text = self._get(BASE + "/" + vid)
        tm = re.search(r'property="og:title"[^>]*content="([^"]+)"', text)
        om = re.search(r'property="og:image"[^>]*content="([^"]+)"', text)
        name = html.unescape(tm.group(1)).strip() if tm else vid
        return {"list": [{"vod_id": vid, "vod_name": name,
                          "vod_pic": html.unescape(om.group(1)) if om else "",
                          "vod_content": name, "vod_play_from": "RedTube",
                          "vod_play_url": "正片$" + vid}]}
    def searchContentPage(self, key, quick, pg):
        pg = int(pg or 1)
        url = BASE + "/?search=" + urllib.parse.quote(key) + (f"&page={pg}" if pg > 1 else "")
        return {"list": self._list(self._get(url)), "page": pg,
                "pagecount": 9999, "limit": 60, "total": 999999}
    def searchContent(self, key, quick, pg="1"):
        return self.searchContentPage(key, quick, pg)
    def _streams(self, text):
        i = text.find('"mediaDefinitions"')
        if i < 0: return []
        j = text.find("[", i)
        if j < 0: return []
        depth, in_str, esc = 0, False, False
        raw = ""
        for k in range(j, len(text)):
            c = text[k]
            if in_str:
                if esc: esc = False
                elif c == "\\": esc = True
                elif c == '"': in_str = False
                continue
            if c == '"': in_str = True
            elif c == "[": depth += 1
            elif c == "]":
                depth -= 1
                if depth == 0:
                    raw = text[j:k+1]; break
        try:
            defs = json.loads(raw)
        except Exception:
            return []
        out = []
        for d in defs:
            if not isinstance(d, dict) or d.get("format") not in ("hls", "mp4"): continue
            u = html.unescape(str(d.get("videoUrl") or "")).replace("\\/", "/")
            if u.startswith("//"): u = "https:" + u
            if u.startswith("/"): u = BASE + u
            if not u.startswith("https://") or "premium" in u: continue
            if ".m3u8" in u or ".mp4" in u:
                out.append((1 if d["format"] == "hls" else 0,
                            int(d.get("height") or 0), u))
                continue
            # remote 定义: 请求该地址拿 JSON 列表
            rows = []
            for _ in range(2):
                try:
                    r = self.session.get(u, headers=dict(self.headers, Accept="application/json"),
                                         timeout=12, verify=False)
                    rows = r.json()
                    break
                except Exception:
                    rows = []
            try:
                if isinstance(rows, dict): rows = [rows]
                for row in rows:
                    if not isinstance(row, dict) or row.get("format") not in ("hls", "mp4"): continue
                    ru = html.unescape(str(row.get("videoUrl") or "")).replace("\\/", "/")
                    if ru.startswith("//"): ru = "https:" + ru
                    if ru.startswith("/"): ru = BASE + ru
                    if ru.startswith("https://") and "premium" not in ru \
                            and (".m3u8" in ru or ".mp4" in ru):
                        out.append((1 if row["format"] == "hls" else 0,
                                    int(row.get("height") or 0), ru))
            except Exception:
                pass
        out.sort(key=lambda x: (-x[0], -x[1]))
        seen, urls = set(), []
        for _, _, u in out:
            if u not in seen:
                seen.add(u); urls.append(u)
        return urls
    def playerContent(self, flag, id, vipFlags):
        vid = str(id).split("|")[0]
        urls = self._streams(self._get(BASE + "/" + vid))
        if urls:
            return {"parse": 0, "playUrl": "", "url": urls[0],
                    "header": {"User-Agent": self.ua, "Referer": BASE + "/"}}
        return {"parse": 1, "playUrl": "", "url": BASE + "/" + vid,
                "header": {"User-Agent": self.ua, "Referer": BASE + "/"}}
