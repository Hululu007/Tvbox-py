# coding=utf-8
# 69AI短剧 (ktvjy.69aidj.click) - 只做 AI短剧 分类
# 结构: /vodtype/7507gz[_页].html 全部; /subject/<标签>[/页] 标签; /seek?keyword=&p= 搜索
# 详情/播放: /item/<id>.html?j=集数, 页面 video data-src 为 m3u8 直链
# ext 可填 cf_clearance Cookie 字符串或 {"cookie": "..."} 应对 Cloudflare 验证
import re, html, json, time, requests, urllib.parse
from concurrent.futures import ThreadPoolExecutor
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
        self._rank_cache = (0, [])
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
        s = re.sub(r"<zq-h[^>]*>.*?</zq-h>", "", s or "", flags=re.S)
        s = re.sub(r"[\u200b-\u200f\u2060-\u2064\ufeff\u034f]", "", s)
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html.unescape(s))).strip()

    def _clean_html(self, s):
        s = re.sub(r"<zq-h[^>]*>.*?</zq-h>", "", s or "", flags=re.S)
        return re.sub(r"[\u200b-\u200f\u2060-\u2064\ufeff\u034f]", "", s)

    def _ep_remark(self, raw):
        # 徽标带零宽字符/隐藏干扰字, 清洗后规范成「更新至X集」
        t = self._txt(raw)
        m = re.search(r"更新至\s*0*(\d+)\s*集", t) or re.search(r"共\s*0*(\d+)\s*集", t)
        if m:
            return "更新至%s集" % m.group(1)
        m = re.search(r"0*(\d+)\s*集", t)
        if m:
            return "共%s集" % m.group(1)
        return t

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
            name = self._txt(title)
            if not name or any(w in name for w in AD_WORDS):
                continue
            ep = re.search(r'class="aj-ep">(.*?)</span>', inner, re.S)
            remark = self._ep_remark(ep.group(1)) if ep else ""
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
        classes = [{"type_id": "all", "type_name": "AI短剧"},
                   {"type_id": "rank", "type_name": "集数排名"}]
        classes += [{"type_id": "tag:" + t, "type_name": t} for t in TAGS]
        return {"class": classes, "filters": {}}

    def homeVideoContent(self):
        text = self._get(HOST + "/vodtype/" + AI_TYPE + ".html")
        return {"list": self._cards(text)[:20]}


    def _fetch(self, url):
        for _ in range(2):
            try:
                r = requests.get(url, headers=self.headers, timeout=20)
                r.encoding = "utf-8"
                if r.status_code == 200 and len(r.text) > 500:
                    return r.text
            except Exception:
                pass
        return ""

    def _ranking(self):
        ts, items = self._rank_cache
        if items and time.time() - ts < 1800:
            return items
        first = self._get(HOST + "/vodtype/" + AI_TYPE + ".html")
        pagecount, _ = self._pagecount(first, self._cards(first))
        urls = [HOST + "/vodtype/" + AI_TYPE + ("_%d" % pg if pg > 1 else "") + ".html"
                for pg in range(2, pagecount + 1)]
        texts = [first]
        if urls:
            with ThreadPoolExecutor(max_workers=16) as ex:
                got = list(ex.map(self._fetch, urls))
            failed = [u for u, t in zip(urls, got) if not t]
            if failed:
                with ThreadPoolExecutor(max_workers=8) as ex:
                    retry = dict(zip(failed, ex.map(self._fetch, failed)))
                got = [t or retry.get(u, "") for u, t in zip(urls, got)]
            texts += got
        best = {}
        for text in texts:
            for it in self._cards(text):
                m = re.search(r"(\d+)集", it["vod_remarks"])
                ep = int(m.group(1)) if m else 0
                if ep <= 0:
                    continue
                old = best.get(it["vod_id"])
                if not old or ep > old[0]:
                    best[it["vod_id"]] = (ep, it)
        ranked = sorted(best.values(), key=lambda x: -x[0])
        items = []
        for i, (ep, it) in enumerate(ranked, 1):
            items.append({"vod_id": it["vod_id"], "vod_name": it["vod_name"],
                          "vod_pic": it["vod_pic"],
                          "vod_remarks": "第%d名 · 共%d集" % (i, ep)})
        if items:
            self._rank_cache = (time.time(), items)
        return items

    def categoryContent(self, tid, pg, filter, extend):
        pg = max(1, int(pg or 1))
        if tid == "rank":
            items = self._ranking()
            total = len(items)
            pagecount = max(1, (total + 49) // 50)
            return {"list": items[(pg - 1) * 50: pg * 50], "page": pg,
                    "pagecount": pagecount, "limit": 50, "total": total}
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

    def _parse_eps(self, text, href, total):
        # 截取 aj-eps-list 完整区块(数 div 层级, 避免内层 div 截断)
        block = ""
        start = text.find("aj-eps-list")
        if start >= 0:
            tag_start = text.rfind("<div", 0, start)
            pos = text.find(">", start)
            if tag_start >= 0 and pos >= 0:
                depth, i = 1, pos + 1
                while i < len(text) and depth > 0:
                    nxt_open = text.find("<div", i)
                    nxt_close = text.find("</div>", i)
                    if nxt_close < 0:
                        break
                    if 0 <= nxt_open < nxt_close:
                        depth += 1
                        i = nxt_open + 4
                    else:
                        depth -= 1
                        i = nxt_close + 6
                block = text[pos + 1:i - 6] if depth == 0 else text[pos + 1:]
        found = {}
        for a_tag in re.findall(r"<a\b[^>]*>", block):
            href_m = re.search(r'href="([^"]+)"', a_tag)
            if not href_m:
                continue
            ep_href = html.unescape(href_m.group(1)).strip()
            title_m = re.search(r'title="([^"]*)"', a_tag)
            # 集名带隐藏干扰字, 必须清洗, 否则 Yingxia 解析不出选集按钮
            title = self._txt(title_m.group(1)) if title_m else ""
            j_m = re.search(r"[?&]j=(\d+)", ep_href)
            num_m = re.search(r"第\s*0*(\d+)\s*集", title) or re.search(r"0*(\d+)", title)
            num = int(j_m.group(1)) if j_m else (int(num_m.group(1)) if num_m else 0)
            if num <= 0:
                num = 1 if ep_href.split("?")[0] == href.split("?")[0] else len(found) + 1
            if num not in found:
                found[num] = ep_href
        # 数量与「共X集」不一致时用 ?j= 构造兜底
        if total > 0 and len(found) < total:
            base = href.split("?")[0]
            for n in range(1, total + 1):
                if n not in found:
                    found[n] = base if n == 1 else "%s?j=%d" % (base, n)
        if not found:
            return ["第01集$" + href]
        return ["第%02d集$%s" % (n, found[n]) for n in sorted(found)]

    def detailContent(self, ids):
        href = ids[0]
        url = self._fix(href)
        text = self._get(url)
        name_m = re.search(r'data-fav-name="([^"]*)"', text) or re.search(r"<title>(.*?)\s*第", text, re.S)
        name = self._txt(name_m.group(1)) if name_m else ""
        pic_m = re.search(r'<video[^>]+poster="([^"]+)"', text)
        pic = self._fix(pic_m.group(1)) if pic_m else ""
        remark_m = re.search(r'选集</b><span>共\s*(\d+)\s*集\s*·\s*([^<]*)</span>', self._clean_html(text))
        remark = ("共%s集" % remark_m.group(1)) if remark_m else ""
        if remark_m and self._txt(remark_m.group(2)) and "集" not in self._txt(remark_m.group(2)):
            remark += " · " + self._txt(remark_m.group(2))
        total_m = re.search(r"共\s*(\d+)\s*集", remark)
        total = int(total_m.group(1)) if total_m else 0
        eps = self._parse_eps(text, href, total)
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
