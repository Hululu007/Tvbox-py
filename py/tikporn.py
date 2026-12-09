# coding=utf-8
# Tik.porn (tik.porn) short videos, TVBox Spider, converted from i短剧 hp-tikporn plugin.
# Verified 2026-12-09 on sg-sgp07 (SG IP): list 11, MP4 direct parse=0 stream 206.
# VM proxy IP got CF 403 block; phone network may differ.
# Data: Next.js __NEXT_DATA__ props.pageProps (videos/initialRelatedVideos/initialVideoResults/
# firstVideo.source(s).src mp4|m3u8 direct).
import re, json, html, requests, urllib.parse
from base.spider import Spider

class Spider(Spider):
    def getName(self): return "Tik.porn"
    def init(self, extend=""):
        self.host = "https://tik.porn"
        self.ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36"
        self.session = requests.Session()
        self.headers = {"User-Agent": self.ua, "Accept-Language": "en-US,en;q=0.9", "Referer": self.host + "/"}
        self.cache = {}
        self.cursor_ids = []   # seen ids for recommend pagination
        self.cursor_next = ""  # last id of previous page
        self.cursor_page = 0
    def _props(self, path):
        if path in self.cache: return self.cache[path]
        props = {}
        try:
            r = self.session.get(self.host + path, headers=self.headers, timeout=30, verify=False)
            m = re.search(r'id="__NEXT_DATA__"[^>]*>([\s\S]*?)</script>', r.text)
            if r.status_code == 200 and m:
                props = (json.loads(m.group(1)).get("props") or {}).get("pageProps") or {}
        except Exception:
            props = {}
        self.cache[path] = props
        return props
    def _item(self, v):
        vid = str((v or {}).get("id") or (v or {}).get("video_id") or "")
        if not re.fullmatch(r"[1-9]\d{0,11}", vid): return None
        title = ((v.get("metadata") or {}).get("title") or v.get("action_name")
                 or (v.get("texts") or {}).get("title") or "")
        if not title: return None
        cover = v.get("poster") or v.get("poster_url") or ""
        if cover.startswith("//"): cover = "https:" + cover
        if ".invalid" in cover: cover = ""
        remarks = str(v.get("duration") or "")
        return {"vod_id": vid, "vod_name": html.unescape(str(title)).strip(),
                "vod_pic": cover, "vod_remarks": remarks}
    def _items(self, rows, exclude=()):
        out, seen = [], set(exclude)
        for v in rows or []:
            it = self._item(v)
            if it and it["vod_id"] not in seen:
                seen.add(it["vod_id"]); out.append(it)
        return out
    def _recommend(self, pg):
        if pg <= 1 or pg <= self.cursor_page:
            self.cursor_ids, self.cursor_next, self.cursor_page = [], "", 0
        items = []
        while self.cursor_page < pg:
            if not self.cursor_next:
                p = self._props("/")
                rows = list(((p.get("videos") or {}).get("data") or [])) \
                    + list(((p.get("initialRelatedVideos") or {}).get("data") or []))
                items = self._items(rows)
            else:
                p = self._props("/video/" + self.cursor_next)
                rows = (p.get("initialRelatedVideos") or {}).get("data") or []
                items = self._items(rows, exclude=self.cursor_ids)
            if not items: break
            self.cursor_ids = (self.cursor_ids + [i["vod_id"] for i in items])[-200:]
            self.cursor_next = items[-1]["vod_id"]
            self.cursor_page += 1
        return items if self.cursor_page == pg else []
    def homeContent(self, filter):
        return {"class": [{"type_id": "recommend", "type_name": "推荐"}],
                "list": self._recommend(1), "filters": {}}
    def homeVideoContent(self):
        return {"list": self._recommend(1)}
    def categoryContent(self, cid, pg, filter, ext):
        pg = int(pg or 1)
        return {"page": pg, "pagecount": 9999, "limit": 30, "total": 999999,
                "list": self._recommend(pg)}
    def _video(self, vid):
        p = self._props("/video/" + vid)
        v = p.get("firstVideo") or {}
        return v if str(v.get("id")) == str(vid) else {}
    def detailContent(self, ids):
        vid = str(ids[0])
        m = re.search(r"(\d{1,12})", vid); vid = m.group(1) if m else vid
        v = self._video(vid)
        it = self._item(v) or {"vod_id": vid, "vod_name": vid, "vod_pic": "", "vod_remarks": ""}
        tags = []
        for tag in [v.get("action")] + list(v.get("tags") or []):
            name = (tag or {}).get("name") if isinstance(tag, dict) else None
            if name and name not in tags: tags.append(name)
        return {"list": [{**it, "vod_actor": " ".join(tags[:10]), "vod_content": it["vod_name"],
                          "vod_play_from": "Tik.porn", "vod_play_url": "播放$" + vid}]}
    def searchContentPage(self, key, quick, pg):
        pg = int(pg or 1)
        p = self._props("/?s=%s&page=%d" % (urllib.parse.quote(key or ""), pg))
        data = (p.get("initialVideoResults") or {}).get("data") or []
        return {"list": self._items(data), "page": pg, "pagecount": 9999, "limit": 30, "total": 999999}
    def searchContent(self, key, quick, pg="1"):
        return self.searchContentPage(key, quick, pg)
    def playerContent(self, flag, id, vipFlags):
        vid = str(id)
        m = re.search(r"(\d{1,12})", vid); vid = m.group(1) if m else vid
        self.cache.pop("/video/" + vid, None)
        v = self._video(vid)
        for s in [v.get("source")] + list(v.get("sources") or []):
            u = (s or {}).get("src") or "" if isinstance(s, dict) else ""
            if u.startswith("//"): u = "https:" + u
            if u.startswith("https://") and re.search(r"\.(mp4|m3u8)(\?|$)", u, re.I) and ".invalid" not in u:
                return {"parse": 0, "playUrl": "", "url": u,
                        "header": {"User-Agent": self.ua, "Referer": self.host + "/"}}
        return {"parse": 1, "playUrl": "", "url": "%s/video/%s" % (self.host, vid),
                "header": {"User-Agent": self.ua, "Referer": self.host + "/"}}
