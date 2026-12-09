# coding=utf-8
# TVBox Python Spider: 634影视 (634.tv, MacCMS10)
# Converted from i短剧 plugin com.idj.bundled.tx634 v1.1.2; 动漫分类已按要求去掉
import re, html, json, requests, urllib.parse
from base.spider import Spider

BASE = "https://634.tv"
CATS = [("1","麻豆视频"),("2","日本视频"),("3","欧美视频"),("5","国产视频"),
        ("6","麻豆原创"),("7","91制片厂"),("8","天美传媒"),("9","蜜桃影像"),
        ("10","星空传媒"),("11","皇家华人"),("12","精东影业")]
IMG_MIRROR = "https://t27.cdn2020.com"
IMG_OK = ("thjpg16.vip","thjpg12.top","thjpg15.vip","98jpg1.vip","98jpg2.vip",
          "qmjpg20.xyz","cctv05.com","thm3u8.co","cdn2020.com","97img.com","jpm3u8.vip","hs100.top")


BLOCKED = ("underage","preteen","loli","shota","schoolgirl","jailbait",
           "未成年","幼女","萝莉","蘿莉","中学生","中學生","小学生","小學生","偷拍")
def _safe(title):
    t = (title or "").lower()
    return not any(b in t for b in BLOCKED)

class Spider(Spider):
    def getName(self): return "634影视"
    def init(self, extend=""):
        self.ua = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.5 Mobile/15E148 Safari/604.1"
        self.session = requests.Session()
        self.headers = {"User-Agent": self.ua, "Referer": BASE + "/",
                        "Accept-Language": "zh-CN,zh;q=0.9"}
    def _get(self, url):
        for _ in range(2):
            try:
                r = self.session.get(url, headers=self.headers, timeout=15, verify=False)
                r.encoding = "utf-8"
                if r.status_code == 200 and r.text:
                    return r.text
            except Exception:
                pass
        return ""
    def _txt(self, s):
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html.unescape(s or ""))).strip()
    def _cover(self, u):
        u = html.unescape(u or "").strip()
        if u.startswith("//"): u = "https:" + u
        m = re.match(r"https?://([^/]+)(/.*)?$", u)
        if not m: return ""
        host, path = m.group(1).split(":")[0].lower(), m.group(2) or "/"
        if any(host == d or host.endswith("." + d) for d in IMG_OK): return u
        if path.startswith("/video/m3u8/"): return IMG_MIRROR + path
        return ""
    def _list(self, text):
        out, seen = [], set()
        for href, title, pic in re.findall(
                r'<a[^>]*class="[^"]*stui-vodlist__thumb[^"]*"[^>]*href="([^"]+)"[^>]*title="([^"]*)"[^>]*data-original="([^"]*)"', text):
            m = re.search(r"/vod/play/id/(\d+)/", href)
            if not m or m.group(1) in seen: continue
            name = self._txt(title)
            if not name or not _safe(name): continue
            seen.add(m.group(1))
            out.append({"vod_id": m.group(1), "vod_name": name,
                        "vod_pic": self._cover(pic), "vod_remarks": ""})
        return out
    def homeContent(self, filter):
        items = self._list(self._get(BASE + "/index.php/vod/show/id/1/page/1.html"))
        items = [i for i in items if i["vod_pic"]] or items
        return {"class": [{"type_id": i, "type_name": n} for i, n in CATS],
                "list": items, "filters": {}}
    def homeVideoContent(self):
        return {"list": self.homeContent(False)["list"]}
    def categoryContent(self, cid, pg, filter, ext):
        pg = int(pg or 1)
        items = self._list(self._get(f"{BASE}/index.php/vod/show/id/{cid}/page/{pg}.html"))
        return {"page": pg, "pagecount": 9999, "limit": 36, "total": 999999, "list": items}
    def detailContent(self, ids):
        vid = str(ids[0])
        text = self._get(f"{BASE}/index.php/vod/detail/id/{vid}.html")
        m = re.search(r"<h1[^>]*>([\s\S]*?)</h1>", text)
        name = re.sub(r"\s*[0-9]+(\.[0-9]+)?$", "", self._txt(m.group(1))) if m else vid
        pm = re.search(r'stui-content__thumb[\s\S]{0,400}?data-original="([^"]+)"', text) \
            or re.search(r'property="og:image"[^>]+content="([^"]+)"', text)
        pic = self._cover(pm.group(1)) if pm else ""
        lines, urls = [], []
        for sid in (1, 2, 3):
            lines.append(f"线路{sid}")
            urls.append(f"正片${vid}|{sid}")
        return {"list": [{"vod_id": vid, "vod_name": name, "vod_pic": pic,
                          "vod_content": name, "vod_play_from": "$$$".join(lines),
                          "vod_play_url": "$$$".join(urls)}]}
    def searchContentPage(self, key, quick, pg):
        pg = int(pg or 1)
        kw = urllib.parse.quote(key)
        path = f"/index.php/vod/search/wd/{kw}.html" if pg <= 1 \
            else f"/index.php/vod/search/page/{pg}/wd/{kw}.html"
        return {"list": self._list(self._get(BASE + path)), "page": pg,
                "pagecount": 9999, "limit": 36, "total": 999999}
    def searchContent(self, key, quick, pg="1"):
        return self.searchContentPage(key, quick, pg)
    def playerContent(self, flag, id, vipFlags):
        vid, _, sid = str(id).partition("|")
        sid = sid or "1"
        text = self._get(f"{BASE}/index.php/vod/play/id/{vid}/sid/{sid}/nid/1.html")
        url = ""
        i = text.find("player_aaaa")
        if i >= 0:
            j = text.find("{", i)
            depth, in_str, esc = 0, False, False
            for k in range(j, len(text)):
                c = text[k]
                if in_str:
                    if esc: esc = False
                    elif c == "\\": esc = True
                    elif c == '"': in_str = False
                    continue
                if c == '"': in_str = True
                elif c == "{": depth += 1
                elif c == "}":
                    depth -= 1
                    if depth == 0:
                        try: url = json.loads(text[j:k+1]).get("url", "")
                        except Exception: url = ""
                        break
        url = html.unescape(url or "").replace("\\/", "/")
        if url.startswith("//"): url = "https:" + url
        ok = url.startswith("http") and ".invalid" not in url
        return {"parse": 0 if ok else 1, "playUrl": "",
                "url": url if ok else f"{BASE}/index.php/vod/play/id/{vid}/sid/{sid}/nid/1.html",
                "header": {"User-Agent": self.ua, "Referer": BASE + "/"}}
