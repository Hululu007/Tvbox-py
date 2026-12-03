# -*- coding: utf-8 -*-
# hsck_333_v8.py  |  https://333.9959hsck.cc

import json
import re
import ssl
import urllib.parse
import urllib.request

from base.spider import Spider


class Spider(Spider):

    def getName(self):
        return "黄色仓库"

    def getDependence(self):
        return ""

    def init(self, extend=""):
        self.extend = extend
        self.host = "https://333.9959hsck.cc"
        self.api = self.host + "/api.php/provide/vod/"
        self.ajax = self.host + "/index.php/ajax/data"
        self.ua = ("Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36")
        self.ctx = ssl.create_default_context()
        self.ctx.check_hostname = False
        self.ctx.verify_mode = ssl.CERT_NONE

    def homeContent(self, filter):
        result = {"class": [], "list": []}
        try:
            data = self._api({"ac": "list"})
            for c in data.get("class", []):
                tid = str(c.get("type_id"))
                if tid in ("25", "27"):
                    continue
                result["class"].append({
                    "type_id": tid,
                    "type_name": c.get("type_name", "")
                })
        except Exception:
            pass
        return result

    def homeVideoContent(self):
        return {"list": []}

    def categoryContent(self, tid, pg, filter, extend):
        result = {"list": [], "page": 1, "pagecount": 1, "limit": 10, "total": 0}
        try:
            page = int(pg)
        except Exception:
            page = 1
        result["page"] = page
        try:
            data = self._ajax(str(tid), page)
            result["pagecount"] = int(data.get("pagecount", 1) or 1)
            result["limit"] = int(data.get("limit", 10) or 10)
            result["total"] = int(data.get("total", 0) or 0)
            for v in data.get("list", []):
                result["list"].append(self._vod(v))
        except Exception:
            pass
        return result

    def detailContent(self, ids):
        result = {"list": []}
        try:
            if isinstance(ids, list):
                vid = str(ids[0])
            else:
                vid = str(ids).strip("[]\"' ")
            data = self._api({"ac": "detail", "ids": vid})
            arr = data.get("list", [])
            if not arr:
                return result
            v = arr[0]
            vod = self._vod(v)
            vod["vod_content"] = re.sub(r"<[^>]+>", "", v.get("vod_content", "") or "").strip()
            vod["vod_play_from"] = v.get("vod_play_from", "") or ""
            vod["vod_play_url"] = v.get("vod_play_url", "") or ""
            result["list"].append(vod)
        except Exception:
            pass
        return result

    def searchContent(self, key, quick, pg="1"):
        result = {"list": [], "page": 1}
        try:
            page = int(pg)
        except Exception:
            page = 1
        result["page"] = page
        try:
            data = self._api({"ac": "detail", "wd": key, "pg": page})
            for v in data.get("list", []):
                result["list"].append(self._vod(v))
        except Exception:
            pass
        return result

    def playerContent(self, flag, id, vipFlags):
        result = {"parse": 0, "url": "", "header": {}}
        try:
            url = str(id or "").strip()
            if "#" in url:
                url = url.split("#")[0]
            if "$" in url:
                url = url.rsplit("$", 1)[-1]
            if url.startswith("http"):
                result["url"] = url
                result["header"] = {
                    "User-Agent": self.ua,
                    "Referer": self.host + "/"
                }
            else:
                result["parse"] = 1
                result["url"] = self.host + "/"
        except Exception:
            pass
        return result

    def _api(self, params):
        try:
            url = self.api + "?" + urllib.parse.urlencode(params)
            req = urllib.request.Request(url, headers={"User-Agent": self.ua})
            resp = urllib.request.urlopen(req, timeout=8, context=self.ctx)
            return json.loads(resp.read().decode("utf-8", "replace"))
        except Exception:
            return {}

    def _ajax(self, tid, page=1):
        try:
            params = {"mid": "1", "tid": str(tid), "page": str(page)}
            url = self.ajax + "?" + urllib.parse.urlencode(params)
            req = urllib.request.Request(url, headers={"User-Agent": self.ua})
            resp = urllib.request.urlopen(req, timeout=8, context=self.ctx)
            return json.loads(resp.read().decode("utf-8", "replace"))
        except Exception:
            return {}

    def _vod(self, v):
        return {
            "vod_id": str(v.get("vod_id", "")),
            "vod_name": v.get("vod_name", "") or "",
            "vod_pic": v.get("vod_pic", "") or "",
            "vod_remarks": v.get("vod_remarks", "") or "",
            "vod_year": str(v.get("vod_year", "") or ""),
            "vod_area": v.get("vod_area", "") or "",
            "vod_actor": v.get("vod_actor", "") or "",
            "vod_director": v.get("vod_director", "") or "",
        }