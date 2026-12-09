# coding=utf-8
# Verified 2026-12-09 on sg-sgp07 (SG IP): list 20, detail, MP4 direct parse=0 stream 206.
# VM proxy IP timed out on API; phone network may differ.
# PopkonTV 短视频 (www.popkontv.com) - converted from i短剧 hp-popkontv-shortvideo.js
# API: POST /api/proxy/vod/v1/list {category:1,groupCode:20,pageNum,pageSize:20,sortType:2,partnerCode:"P-00001",signId:""}
#      POST /api/proxy/vod/v1/detail {idx,...} -> data.vodAddress (MP4 direct), vodPoster, hashTags
# No search in original plugin; none invented here.
import re, requests, urllib.parse
from base.spider import Spider

BLOCKED = ["underage","minor","preteen","child","loli","shota","jailbait","rape","forced",
 "未成年","幼女","萝莉","蘿莉","中学生","小学生","强奸","強姦","偷拍"]

class Spider(Spider):
    def getName(self): return "PopkonTV短视频"
    def init(self, extend=""):
        self.host = "https://www.popkontv.com"
        self.api = self.host + "/api/proxy/vod/v1"
        self.ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36"
        self.session = requests.Session()
        self.headers = {"User-Agent": self.ua, "Origin": self.host, "Referer": self.host + "/",
                        "Accept-Language": "ko-KR,ko;q=0.9"}
        self.cats = [{"type_id": "recommend", "type_name": "推荐"}]
    def _api(self, path, body):
        try:
            payload = dict(body, partnerCode="P-00001", signId="")
            r = self.session.post(self.api + path, json=payload, headers=self.headers, timeout=20)
            if r.status_code != 200: return None
            d = r.json()
            return d.get("data") if d.get("statusCd") == "S2000" else None
        except Exception:
            return None
    def _safe(self, t):
        s = " " + (t or "").lower() + " "
        return not any(x in s for x in BLOCKED)
    def _pic(self, u):
        u = str(u or "").strip()
        if u.startswith("//"): u = "https:" + u
        return u if u.startswith("https://") and ".invalid" not in u else ""
    def _list(self, pg):
        data = self._api("/list", {"category": 1, "groupCode": 20, "pageNum": pg, "pageSize": 20, "sortType": 2})
        out, seen = [], set()
        for v in (data or {}).get("vodList") or []:
            vid = str(v.get("idx") or "")
            title = str(v.get("vodTitle") or "").strip()
            if not re.match(r"^[1-9]\d{0,8}$", vid) or not title or vid in seen: continue
            if not self._safe(title): continue
            seen.add(vid)
            remark = str(v.get("ago") or v.get("viewCntComma") or "")
            out.append({"vod_id": vid, "vod_name": title, "vod_pic": self._pic(v.get("thumbnailUrl")),
                        "vod_remarks": remark})
        return out
    def homeContent(self, filter):
        return {"class": self.cats, "list": self._list(1), "filters": {}}
    def homeVideoContent(self):
        return {"list": self._list(1)}
    def categoryContent(self, cid, pg, filter, ext):
        pg = int(pg or 1)
        return {"page": pg, "pagecount": 9999, "limit": 20, "total": 999999, "list": self._list(pg)}
    def detailContent(self, ids):
        vid = str(ids[0]).strip()
        data = self._api("/detail", {"idx": int(vid)}) if vid.isdigit() else None
        data = data or {}
        name = str(data.get("vodTitle") or vid)
        tags = " ".join([str(x) for x in (data.get("hashTags") or []) if isinstance(x, str)][:10])
        return {"list": [{"vod_id": vid, "vod_name": name, "vod_pic": self._pic(data.get("vodPoster")),
                          "vod_remarks": str(data.get("ago") or ""), "vod_actor": str(data.get("nickName") or ""),
                          "vod_director": tags, "vod_content": str(data.get("contentTxt") or name),
                          "vod_play_from": "PopkonTV", "vod_play_url": "播放$" + vid}]}
    def searchContentPage(self, key, quick, pg):
        return {"list": [], "page": int(pg or 1), "pagecount": 1, "limit": 20, "total": 0}
    def searchContent(self, key, quick, pg="1"):
        return self.searchContentPage(key, quick, pg)
    def playerContent(self, flag, id, vipFlags):
        vid = str(id).strip()
        data = self._api("/detail", {"idx": int(vid)}) if vid.isdigit() else None
        u = self._pic((data or {}).get("vodAddress"))
        if u: u = urllib.parse.quote(u, safe=":/?&=#%")
        if u and ".mp4" in u.lower():
            return {"parse": 0, "playUrl": "", "url": u, "header": self.headers}
        return {"parse": 1, "playUrl": "", "url": self.host + "/clip/" + vid, "header": self.headers}
