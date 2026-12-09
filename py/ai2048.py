# coding=utf-8
# 2048AI (2048ai4.com 麻豆传媒AI) - converted from 魔蚁TV ai2048.idjplugin v1.0.1
# Site API moved: plugin used 2048ai4.com/api/v1 (now SPA fallback);
# current frontend bundle points to https://mdaiapi.2346dv1m.work/api/v1
# List: /videos?page&size&categoryId, cats: /categories?type=video,
# search: /videos/search?q, detail: /videos/{id}
# Play: videoUrl path -> /m3u8/proxy?path=<path> (AES-128 HLS, signed segments)
# Cover: coverEncrypted -> /image/proxy?path=<path>&size=medium
import re, html, json, requests, urllib.parse
from base.spider import Spider

class Spider(Spider):
    def getName(self): return "2048AI"
    def init(self, extend=""):
        self.host = "https://2048ai4.com"
        self.api = "https://mdaiapi.2346dv1m.work/api/v1"
        self.ua = "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
        self.session = requests.Session()
        self.cache = {}
        self.headers = {"User-Agent": self.ua, "Accept": "application/json, text/plain, */*",
                        "Accept-Language": "zh-CN,zh;q=0.9", "Referer": self.host + "/"}
        self.cats = []
    def _api(self, path, params=None):
        url = self.api + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        if url in self.cache: return self.cache[url]
        data = None
        for _ in range(2):
            try:
                r = self.session.get(url, headers=self.headers, timeout=15)
                if r.status_code == 200:
                    j = r.json()
                    if j.get("code") == 200:
                        data = j.get("data")
                        break
            except Exception:
                pass
        self.cache[url] = data
        return data
    def _cover(self, u):
        u = (u or "").strip()
        if not u or ".invalid" in u: return ""
        m = re.match(r"https?://[^/]+/(.+)$", u)
        path = m.group(1) if m else u.lstrip("/")
        return self.api + "/image/proxy?path=" + urllib.parse.quote(path, safe="") + "&size=medium"
    def _dur(self, sec):
        sec = int(sec or 0)
        return "%d:%02d" % (sec // 60, sec % 60) if sec else ""
    def _item(self, v):
        if not v or v.get("id") is None: return None
        title = re.sub(r"\s+", " ", str(v.get("title") or v["id"])).strip()
        remarks = " · ".join(x for x in [v.get("categoryName"), self._dur(v.get("durationSec"))] if x)
        return {"vod_id": str(v["id"]), "vod_name": title,
                "vod_pic": self._cover(v.get("coverUrl")), "vod_remarks": remarks}
    def _list(self, data):
        arr = []
        if isinstance(data, dict):
            arr = data.get("items") or data.get("content") or data.get("list") or []
        out, seen = [], set()
        for v in arr:
            it = self._item(v)
            if it and it["vod_id"] not in seen:
                seen.add(it["vod_id"]); out.append(it)
        return out
    def _categories(self):
        if self.cats: return self.cats
        data = self._api("/categories", {"type": "video"})
        cats = []
        if isinstance(data, list):
            for c in data:
                if c.get("id") is None or c.get("enabled") is False: continue
                if c.get("type") == "post": continue
                cats.append({"type_id": str(c["id"]), "type_name": str(c.get("name") or c["id"])})
        self.cats = cats or [{"type_id": "27", "type_name": "每日更新"}]
        return self.cats
    def homeContent(self, filter):
        data = self._api("/videos", {"page": 1, "size": 48})
        return {"class": self._categories(), "list": self._list(data), "filters": {}}
    def homeVideoContent(self):
        return {"list": self._list(self._api("/videos", {"page": 1, "size": 48}))}
    def categoryContent(self, cid, pg, filter, ext):
        pg = int(pg or 1)
        params = {"page": pg, "size": 30}
        cid = re.sub(r"[^0-9]", "", str(cid or ""))
        if cid: params["categoryId"] = cid
        data = self._api("/videos", params)
        items = self._list(data)
        total = data.get("total") if isinstance(data, dict) else None
        pagecount = (int(total) + 29) // 30 if total else 9999
        return {"page": pg, "pagecount": pagecount, "limit": 30,
                "total": int(total) if total else 999999, "list": items}
    def detailContent(self, ids):
        vid = re.sub(r"[^0-9]", "", str(ids[0]))
        v = self._api("/videos/" + vid) or {}
        it = self._item(v) or {"vod_id": vid, "vod_name": vid, "vod_pic": "", "vod_remarks": ""}
        content = []
        if v.get("categoryName"): content.append("分類：" + str(v["categoryName"]))
        if v.get("authorName"): content.append("作者：" + str(v["authorName"]))
        if v.get("durationSec"): content.append("时长：" + self._dur(v["durationSec"]))
        if v.get("publishedAt"): content.append("發布：" + str(v["publishedAt"])[:10])
        if v.get("viewCount"): content.append("播放：" + str(v["viewCount"]))
        return {"list": [{"vod_id": vid, "vod_name": it["vod_name"], "vod_pic": it["vod_pic"],
                          "vod_remarks": it["vod_remarks"], "vod_content": "\n".join(content),
                          "vod_play_from": "默认线路", "vod_play_url": "正片$" + vid}]}
    def searchContentPage(self, key, quick, pg):
        pg = int(pg or 1)
        data = self._api("/videos/search", {"q": key, "page": pg, "size": 30})
        items = self._list(data)
        total = data.get("total") if isinstance(data, dict) else None
        return {"list": items, "page": pg,
                "pagecount": (int(total) + 29) // 30 if total else 9999,
                "limit": 30, "total": int(total) if total else 999999}
    def searchContent(self, key, quick, pg="1"):
        return self.searchContentPage(key, quick, pg)
    def playerContent(self, flag, id, vipFlags):
        vid = re.sub(r"[^0-9]", "", str(id))
        v = self._api("/videos/" + vid) or {}
        raw = str(v.get("videoUrl") or "").strip()
        if not raw:
            return {"parse": 1, "playUrl": "", "url": self.host + "/", "header": self.headers}
        if re.match(r"https?://", raw, re.I):
            path = re.sub(r"^https?://[^/]+/", "", raw)
        else:
            path = raw.lstrip("/")
        url = self.api + "/m3u8/proxy?path=" + urllib.parse.quote(path, safe="")
        header = {"User-Agent": self.ua, "Referer": self.host + "/", "Accept": "*/*"}
        return {"parse": 0, "playUrl": "", "url": url, "header": header}
