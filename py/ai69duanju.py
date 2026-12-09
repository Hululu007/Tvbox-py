# coding=utf-8
# 69AI短剧 (ktvjy.69aidj.click) - 只做 AI短剧 分类
# 结构: /vodtype/7507gz[_页].html 全部; /subject/<标签>[/页] 标签; /seek?keyword=&p= 搜索
# 详情/播放: /item/<id>.html?j=集数, 页面 video data-src 为 m3u8 直链
# ext 可填 cf_clearance Cookie 字符串或 {"cookie": "..."} 应对 Cloudflare 验证
import re, html, json, requests, urllib.parse
from base.spider import Spider

HOST = "https://ktvjy.69aidj.click"
AI_TYPE = "7507gz"
TAGS = ["短剧", "现代", "都市", "熟女", "大男主", "乱伦", "后宫", "绿帽", "奇幻", "男同",
        "脑洞", "校园", "古风", "sm", "玄幻", "超能力", "系统", "穿越", "职场", "年下"]
AD_WORDS = ["广告", "棋牌", "赌场", "博彩", "澳门", "新葡京", "注册送", "直播间"]


class Spider(Spider):
    def getName(self):
        return "69AI短剧"

    def init(self, extend=""):
        self.ua = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                   "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")
        self.session = requests.Session()
        self.headers = {"User-Agent": self.ua, "Referer": HOST + "/",
                        "Accept-Language": "zh-CN,zh;q=0.9"}
        self.cache = {}
        cookie = ""
        if extend:
            try:
                ext = json.loads(extend)
                cookie = ext.get("cookie") or ext.get("cf_clearance") or ""
                if cookie and "=" not in cookie:
                    cookie = "cf_clearance=" + cookie
            except Exception:
                cookie = extend.strip()
        if cookie:
            self.headers["Cookie"] = cookie

    def _get(self, url):
        if url in self.cache:
            return self.cache[url]
        text = ""
        for _ in range(3):
            try:
                r = self.session.get(url, headers=self.headers, timeout=15)
                r.encoding = "utf-8"
                if r.status_code == 200 and len(r.text) > 500:
                    text = r.text
                    break
            except Exception:
                pass
        self.cache[url] = text
        return text

    def _txt(self, s):
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html.unescape(s or ""))).strip()

    def _fix(self, u):
        u = (u or "").strip()
        if u.startswith("//"):
            return "https:" + u
        if u.startswith("/"):
            return HOST + u
        return u

    def _cards(self, text, ai_only=False):
        out, seen = [], set()
        for href, title, inner in re.findall(
                r'<a class="card aj-card" href="(/item/[^"]+)" title="([^"]*)">(.*?)</a>', text, re.S):
            if href in seen:
                continue
            name = html.unescape(title).strip()
            if not name or any(w in name for w in AD_WORDS):
                continue
            ep = re.search(r'class="aj-ep">([^<]*)</span>', inner)
            remark = ep.group(1).strip() if ep else ""
            if ai_only and not remark:
                continue  # AI短剧卡片带集数徽标, 其他分类没有
            pic_m = re.search(r'<img[^>]+src="([^"]+)"', inner)
            pic = self._fix(pic_m.group(1)) if pic_m else ""
            if any(x in pic for x in [".invalid", ".example", ".test"]):
                pic = ""
            seen.add(href)
            out.append({"vod_id": href, "vod_name": name, "vod_pic": pic,
                        "vod_remarks": remark})
        return out

    def _pagecount(self, text, items):
        pages = [int(p) for p in re.findall(r'href="[^"]*(?:_(\d+)\.html|/(\d+)|[?&]p=(\d+))"[^>]*>\s*(?:\d+|下一页)', text)
                 for p in [next((x for x in p if x), "0")]]
        total_m = re.search(r'([\d,]+)\s*部', self._txt(text))
        total = int(total_m.group(1).replace(",", "")) if total_m else len(items)
        pagecount = max(pages) if pages else max(1, (total + 59) // 60)
        return pagecount, total

    def homeContent(self, filter):
        classes = [{"type_id": "all", "type_name": "AI短剧"}]
        classes += [{"type_id": "tag:" + t, "type_name": t} for t in TAGS]
        return {"class": classes, "filters": {}}

    def homeVideoContent(self):
        text = self._get(HOST + "/vodtype/" + AI_TYPE + ".html")
        return {"list": self._cards(text)[:20]}

    def categoryContent(self, tid, pg, filter, extend):
        pg = max(1, int(pg or 1))
        if tid.startswith("tag:"):
            tag = urllib.parse.quote(tid[4:])
            url = HOST + "/subject/" + tag + ("/" + str(pg) if pg > 1 else "")
        else:
            url = HOST + "/vodtype/" + AI_TYPE + ("_" + str(pg) if pg > 1 else "") + ".html"
        text = self._get(url)
        items = self._cards(text)
        pagecount, total = self._pagecount(text, items)
        return {"list": items, "page": pg, "pagecount": pagecount,
                "limit": 60, "total": total}

    def detailContent(self, ids):
        href = ids[0]
        url = self._fix(href)
        text = self._get(url)
        name_m = re.search(r'data-fav-name="([^"]*)"', text) or re.search(r"<title>(.*?)\s*第", text, re.S)
        name = html.unescape(name_m.group(1)).strip() if name_m else ""
        pic_m = re.search(r'<video[^>]+poster="([^"]+)"', text)
        pic = self._fix(pic_m.group(1)) if pic_m else ""
        remark_m = re.search(r'选集</b><span>共\s*(\d+)\s*集\s*·\s*([^<]*)</span>', text)
        remark = remark_m.group(2).strip() if remark_m else ""
        eps = []
        eps_block = re.search(r'aj-eps-list">(.*?)</div>', text, re.S)
        if eps_block:
            for ep_href, ep_title in re.findall(r'<a href="([^"]+)" title="([^"]*)"', eps_block.group(1)):
                eps.append("%s$%s" % (ep_title.strip(), ep_href))
        if not eps:
            eps = ["第01集$" + href]
        desc_m = re.search(r'剧情简介</[^>]+>\s*<[^>]+>(.*?)</', text, re.S)
        desc = self._txt(desc_m.group(1)) if desc_m else ""
        tags = []
        for t in re.findall(r'href="/subject/([^"]+)"', text):
            t = urllib.parse.unquote(t)
            if t in TAGS and t not in tags:
                tags.append(t)
        vod = {"vod_id": href, "vod_name": name, "vod_pic": pic,
               "vod_remarks": remark, "vod_content": desc,
               "type_name": "AI短剧" + (" / " + " ".join(tags) if tags else ""),
               "vod_play_from": "69AI短剧", "vod_play_url": "#".join(eps)}
        return {"list": [vod]}

    def searchContent(self, key, quick, pg="1"):
        pg = max(1, int(pg or 1))
        url = HOST + "/seek?keyword=" + urllib.parse.quote(key) + "&p=" + str(pg)
        text = self._get(url)
        items = self._cards(text, ai_only=True)
        pagecount, total = self._pagecount(text, items)
        return {"list": items, "page": pg, "pagecount": pagecount,
                "limit": 60, "total": total}

    def playerContent(self, flag, id, vipFlags):
        url = self._fix(id)
        text = self._get(url)
        m = re.search(r'<video[^>]+data-src="([^"]+)"', text)
        header = {"User-Agent": self.ua, "Referer": url}
        if m:
            stream = html.unescape(m.group(1)).strip()
            if stream and not any(x in stream for x in [".invalid", ".example", ".test"]):
                return {"parse": 0, "playUrl": "", "url": stream, "header": header}
        return {"parse": 1, "playUrl": "", "url": url, "header": header}

    def localProxy(self, param):
        return None

    def liveContent(self, url):
        return {"list": []}

    def manualVideoCheck(self):
        return False
