# coding=utf-8
# RedGifs (www.redgifs.com) - converted from i短剧 hp-redgifs.js
# Auth: GET api.redgifs.com/v2/auth/temporary -> Bearer token (no login)
# List/search: GET /v2/gifs/search?search_text=&order=trending|latest&count=20&page=N
# Tags: GET /v1/tags (top tags as categories); Detail/play: GET /v2/gifs/{id} -> urls.hd/sd MP4 direct
import re, html, requests, urllib.parse
from base.spider import Spider

BLOCKED = ["underage","under age","minor ","minors","preteen","pre-teen","child","kid ","kids","loli","shota",
 "schoolgirl","school girl","teen","學生","学生","jailbait","rape","raped","forced","non-consensual","nonconsensual","non consent",
 "drugged","unconscious","sleeping","passed out","hidden cam","hidden camera","spy cam","upskirt",
 "未成年","幼女","萝莉","蘿莉","中学生","中學生","小学生","小學生","强奸","強姦","强暴","迷奸","迷姦","偷拍","下药","下藥"]

class Spider(Spider):
    def getName(self): return "RedGifs"
    def init(self, extend=""):
        self.host = "https://www.redgifs.com"
        self.api = "https://api.redgifs.com"
        self.ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36"
        self.session = requests.Session()
        self.cache = {}
        self.token = ""
        self.headers = {"User-Agent": self.ua, "Referer": self.host + "/", "Accept-Language": "en-US,en;q=0.9"}
    def _auth(self):
        if self.token: return self.token
        try:
            r = self.session.get(self.api + "/v2/auth/temporary", headers=self.headers, timeout=20)
            self.token = str(r.json().get("token") or "") if r.status_code == 200 else ""
        except Exception:
            self.token = ""
        return self.token
    def _api(self, path, params=None):
        for attempt in range(2):
            tok = self._auth()
            if not tok: return {}
            try:
                r = self.session.get(self.api + path, params=params,
                                     headers=dict(self.headers, Authorization="Bearer " + tok), timeout=20)
                if r.status_code == 401 and attempt == 0:
                    self.token = ""; continue
                return r.json() if r.status_code == 200 else {}
            except Exception:
                return {}
        return {}
    def _safe(self, t):
        s = " " + (t or "").lower() + " "
        return not any(x in s for x in BLOCKED)
    def _item(self, g):
        if not isinstance(g, dict): return None
        gid = str(g.get("id") or "")
        if not re.match(r"^[A-Za-z0-9]{4,32}$", gid): return None
        tags = [str(x) for x in (g.get("tags") or []) if isinstance(x, str) and x.strip()]
        title = str(g.get("title") or g.get("name") or g.get("description") or "").strip()
        if not title: title = " ".join(tags[:4]) or gid
        if not self._safe(title + " " + " ".join(tags)): return None
        urls = g.get("urls") or {}
        pic = str(urls.get("thumbnail") or urls.get("poster") or "")
        if not pic.startswith("https://") or ".invalid" in pic: return None
        dur = int(float(g.get("duration") or 0))
        remark = "%d:%02d" % (dur // 60, dur % 60) if dur else ""
        return {"vod_id": gid, "vod_name": title[:120], "vod_pic": pic, "vod_remarks": remark}
    def _listing(self, keyword, order, pg):
        d = self._api("/v2/gifs/search", {"search_text": keyword, "order": order, "count": 20, "page": pg})
        out, seen = [], set()
        for g in d.get("gifs") or []:
            it = self._item(g)
            if it and it["vod_id"] not in seen:
                seen.add(it["vod_id"]); out.append(it)
        return out
    def _cats(self):
        cats = [{"type_id": "trending", "type_name": "热门"},
                {"type_id": "latest", "type_name": "最新"}]
        if "tags" not in self.cache:
            rows = []
            try:
                r = self.session.get(self.api + "/v1/tags", headers=self.headers, timeout=20)
                if r.status_code == 200:
                    rows = [x for x in (r.json().get("tags") or []) if isinstance(x, dict) and x.get("name")]
            except Exception:
                rows = []
            rows.sort(key=lambda x: -int(x.get("count") or 0))
            self.cache["tags"] = [str(x["name"]) for x in rows[:30] if self._safe(str(x["name"]))]
        for name in self.cache["tags"]:
            cats.append({"type_id": "tag:" + name, "type_name": name})
        return cats
    def homeContent(self, filter):
        return {"class": self._cats(), "list": self._listing("", "trending", 1), "filters": {}}
    def homeVideoContent(self):
        return {"list": self._listing("", "trending", 1)}
    def categoryContent(self, cid, pg, filter, ext):
        pg = int(pg or 1)
        if cid == "latest":
            items = self._listing("", "latest", pg)
        elif str(cid).startswith("tag:"):
            items = self._listing(str(cid)[4:], "trending", pg)
        else:
            items = self._listing("", "trending", pg)
        return {"page": pg, "pagecount": 9999, "limit": 20, "total": 999999, "list": items}
    def detailContent(self, ids):
        gid = str(ids[0]).strip()
        d = self._api("/v2/gifs/" + urllib.parse.quote(gid))
        g = d.get("gif") or d
        it = self._item(g) or {"vod_id": gid, "vod_name": gid, "vod_pic": "", "vod_remarks": ""}
        tags = " ".join([str(x) for x in (g.get("tags") or []) if isinstance(x, str)][:10]) if isinstance(g, dict) else ""
        return {"list": [{"vod_id": gid, "vod_name": it["vod_name"], "vod_pic": it["vod_pic"],
                          "vod_remarks": it["vod_remarks"], "vod_actor": tags,
                          "vod_content": str(g.get("description") or it["vod_name"]) if isinstance(g, dict) else it["vod_name"],
                          "vod_play_from": "RedGifs", "vod_play_url": "HD$" + gid + "|hd#SD$" + gid + "|sd"}]}
    def searchContentPage(self, key, quick, pg):
        pg = int(pg or 1)
        return {"list": self._listing(str(key)[:100], "trending", pg),
                "page": pg, "pagecount": 9999, "limit": 20, "total": 999999}
    def searchContent(self, key, quick, pg="1"):
        return self.searchContentPage(key, quick, pg)
    def playerContent(self, flag, id, vipFlags):
        gid, _, qual = str(id).partition("|")
        d = self._api("/v2/gifs/" + urllib.parse.quote(gid.strip()))
        g = d.get("gif") or d
        urls = (g.get("urls") or {}) if isinstance(g, dict) else {}
        order = ["sd", "hd"] if qual == "sd" else ["hd", "sd"]
        for k in order:
            u = str(urls.get(k) or "")
            if u.startswith("https://") and ".mp4" in u and ".invalid" not in u:
                return {"parse": 0, "playUrl": "", "url": u, "header": self.headers}
        return {"parse": 1, "playUrl": "", "url": self.host + "/watch/" + gid.strip(), "header": self.headers}
