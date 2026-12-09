# coding=utf-8
# TVBox Python Spider: 探花视频 (kigr.thdh.cc)
# Converted from i短剧 plugin com.iduanju.video.thdh v1.0.1
# 播放: 详情页主贴封面同目录 index.m3u8, 逐个干净 CDN 镜像实测验证后才返回
import re, html, requests, urllib.parse
from base.spider import Spider

BASE = "https://kigr.thdh.cc"
CLEAN_CDNS = ["https://aoksazysz.com", "https://abfrkjesk.com", "https://xnstuwhdws.com",
              "https://pxyfwsxwsx.com", "https://qfwyshwxsw.com", "https://aoskkaxxz.com"]
FALLBACK_CDNS = ["https://mdutpianzxusifas.com", "https://aosikazyy.com", "https://hjrncplvdqsm.com"]


BLOCKED = ("underage","preteen","loli","shota","schoolgirl","jailbait",
           "未成年","幼女","萝莉","蘿莉","中学生","中學生","小学生","小學生","偷拍")
def _safe(title):
    t = (title or "").lower()
    return not any(b in t for b in BLOCKED)

class Spider(Spider):
    def getName(self): return "探花视频"
    def init(self, extend=""):
        self.ua = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.5 Mobile/15E148 Safari/604.1"
        self.session = requests.Session()
        self.headers = {"User-Agent": self.ua, "Referer": BASE + "/"}
    def _get(self, url, timeout=15):
        try:
            r = self.session.get(url, headers=self.headers, timeout=timeout, verify=False)
            r.encoding = "utf-8"
            return r.text if r.status_code == 200 else ""
        except Exception:
            return ""
    def _txt(self, s):
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html.unescape(s or ""))).strip()
    def _cover(self, u):
        u = html.unescape(u or "").strip()
        if u.startswith("//"): u = "https:" + u
        if u.startswith("/"): u = BASE + u
        if "/upload/mxprocms/" in u: return ""
        m = re.match(r"https?://([^/]+)(/.*)?$", u)
        if not m: return ""
        host, path = m.group(1).lower(), m.group(2) or "/"
        clean_hosts = [c.split("//")[1] for c in CLEAN_CDNS]
        if host in clean_hosts or host.endswith(".thdh.cc"): return u
        if re.match(r"/\d{8}/[^/]+/", path): return CLEAN_CDNS[0] + path
        return u if host in [c.split("//")[1] for c in FALLBACK_CDNS] else ""
    def _cards(self, text):
        out, seen = [], set()
        for href, vid, title, inner in re.findall(
                r'<a[^>]+href="([^"]*/vod/(?:play|detail)/id/(\d+)[^"]*)"[^>]*?(?:title="([^"]*)")?[^>]*>([\s\S]*?)</a>', text):
            if vid in seen: continue
            name = self._txt(title)
            if not name:
                tm = re.search(r'class="module-(?:poster-item|item)-title"[^>]*>([\s\S]*?)</', inner)
                name = self._txt(tm.group(1)) if tm else ""
            if not name or not _safe(name): continue
            im = None
            for attr in ("data-original", "data-src", "data-echo", "src"):
                im = re.search(r'<img[^>]*' + attr + r'="([^"]+)"', inner)
                if im and "/upload/mxprocms/" not in im.group(1):
                    break
            seen.add(vid)
            out.append({"vod_id": vid, "vod_name": name,
                        "vod_pic": self._cover(im.group(1)) if im else "",
                        "vod_remarks": "VIP" if re.search(r"th-vip|VIP", inner) else ""})
        return out
    def homeContent(self, filter):
        text = self._get(BASE + "/index.php/index/home/home.html")
        cats, seen = [], set()
        for tid, name in re.findall(r'href="/index\.php/vod/type/id/(\d+)\.html"[^>]*>([^<]{1,20})<', text):
            name = self._txt(name)
            if tid in seen or not name or "动漫" in name or "漫画" in name: continue
            seen.add(tid)
            cats.append({"type_id": tid, "type_name": name})
        return {"class": cats[:12], "list": self._cards(text)[:60], "filters": {}}
    def homeVideoContent(self):
        return {"list": self.homeContent(False)["list"]}
    def categoryContent(self, cid, pg, filter, ext):
        pg = int(pg or 1)
        path = f"/index.php/vod/type/id/{cid}.html" if pg <= 1 \
            else f"/index.php/vod/type/id/{cid}/page/{pg}.html"
        return {"page": pg, "pagecount": 9999, "limit": 60, "total": 999999,
                "list": self._cards(self._get(BASE + path))}
    def _poster(self, text):
        at = text.find("module-info-poster")
        if at < 0: return ""
        m = None
        for attr in ("data-original", "data-src", "src"):
            m = re.search(attr + r'="([^"]+)"', text[at:at+2000])
            if m and "/upload/mxprocms/" not in m.group(1):
                break
        u = html.unescape(m.group(1)) if m else ""
        if u.startswith("//"): u = "https:" + u
        if u.startswith("/"): u = BASE + u
        return "" if "/upload/mxprocms/" in u else u
    def detailContent(self, ids):
        vid = str(ids[0])
        text = self._get(f"{BASE}/index.php/vod/detail/id/{vid}.html")
        m = re.search(r"<h1[^>]*>([\s\S]*?)</h1>", text)
        name = self._txt(m.group(1)) if m else vid
        dm = re.search(r'class="module-info-introduction-content"[^>]*>([\s\S]*?)</div>', text)
        return {"list": [{"vod_id": vid, "vod_name": name,
                          "vod_pic": self._cover(self._poster(text)),
                          "vod_content": self._txt(dm.group(1))[:1500] if dm else name,
                          "vod_play_from": "高清直连", "vod_play_url": "正片$" + vid}]}
    def searchContentPage(self, key, quick, pg):
        pg = int(pg or 1)
        path = "/index.php/vod/search.html?wd=" + urllib.parse.quote(key) \
            + (f"&page={pg}" if pg > 1 else "")
        return {"list": self._cards(self._get(BASE + path)), "page": pg,
                "pagecount": 9999, "limit": 60, "total": 999999}
    def searchContent(self, key, quick, pg="1"):
        return self.searchContentPage(key, quick, pg)
    def playerContent(self, flag, id, vipFlags):
        vid = str(id).split(":")[0]
        text = self._get(f"{BASE}/index.php/vod/detail/id/{vid}.html")
        poster = self._poster(text)
        m = re.match(r"https?://([^/]+)(/.*/)", poster)
        if m:
            directory = m.group(2)
            for cdn in CLEAN_CDNS + FALLBACK_CDNS:
                url = cdn + directory + "index.m3u8"
                body = self._get(url, timeout=8)
                if "#EXTM3U" in body and ("#EXTINF" in body or "#EXT-X-STREAM-INF" in body):
                    return {"parse": 0, "playUrl": "", "url": url,
                            "header": {"User-Agent": self.ua, "Referer": BASE + "/"}}
        return {"parse": 1, "playUrl": "",
                "url": f"{BASE}/index.php/vod/play/id/{vid}/sid/1/nid/1.html",
                "header": {"User-Agent": self.ua, "Referer": BASE + "/"}}
