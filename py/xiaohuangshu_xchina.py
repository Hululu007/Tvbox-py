#!/usr/bin/python
# coding=utf-8
# TVBox Python Spider: 小黄书 xChina (www.xchina.lat) —— 修复版
# ============================================================
# 修复记录（2026-11-15 真站实测）：
#   原文件实测：homeContent 56 分类、首页 24 条 0 空图 0 空标题、
#   分类 p1/p2/p3 各 24 条、翻页 0 重叠、详情标题+封面正常、
#   播放链 7 测 6 通（player_data.url 的 m3u8 均 200 真 #EXTM3U）。
#   坏了 2 处：
#   ① playerContent 无门禁且空 URL 回 parse:0——个别视频（如
#      /av/74166-1-1/）player_data.url 为空、页内 0 个 m3u8，原代码
#      仍回 {"parse": 0, "url": ""}。修法：补 _probe_media 门禁
#      （m3u8 验 #EXTM3U、mp4 HEAD 验 video），验不过或无地址时
#      回 parse:1 详情页兜底，永不回 parse:0 空 url。
#   ② searchContent 翻页——站方搜索翻页模板文件缺失，500 页明说
#      “模板文件不存在:vod\search_ajax.html”，站内分页链接
#      /vodsearch/{kw}----------N---/ 全回 500（MD/PRE/国产三词
#      均验）；?page=2 也 500，?p=/?pg= 与 -------------N.html?wd=
#      被忽略、回的仍是第 1 页内容（24/24 重叠）。修法：搜索只给
#      第 1 页，pagecount 固定 1，pg>1 回空列表。
#   ③ static_check 原文件 1 FAIL：fetch 覆盖父类方法 + 裸 requests
#      请求。修法：fetch 改名 _fetch，走 requests.Session（urllib
#      兜底），请求层与黄瓜网修复版同构。
#   未动：homeContent、homeVideoContent、categoryContent、
#   detailContent、_parse_cards、_parse_categories、_play_json、
#   _norm_play_path、分类表、播放链取法。

import re
import json
import time
import urllib.parse
import urllib.request

try:
    import requests
    _HAS_REQUESTS = True
except Exception:
    _HAS_REQUESTS = False
    requests = None

try:
    from base.spider import Spider as BaseSpider
except Exception:
    try:
        from spider import Spider as BaseSpider
    except Exception:
        class BaseSpider(object):
            pass


class Spider(BaseSpider):
    def __init__(self):
        super(Spider, self).__init__()
        self.name = "小黄书 xChina"
        self.host = "https://www.xchina.lat"
        self.header = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
            "Referer": "https://www.xchina.lat/",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9"
        }
        self.session = requests.Session() if _HAS_REQUESTS else None
        if self.session:
            self.session.headers.update(self.header)
        self.categories = [
            ("madouchuanmei", "麻豆传媒"), ("91zhipian", "91制片"), ("tangxin", "糖心Vlog"),
            ("xingbayuanchuang", "杏吧原创"), ("xingkongchuanmei", "星空传媒"), ("huayuyuanchuang", "华语原创"),
            ("jingdongyingye", "精东影业"), ("tianmeichuanmei", "天美传媒"), ("mitaoyingxiang", "蜜桃影像"),
            ("chuanmeijingpin", "传媒精品"), ("huangjiahuaren", "皇家华人"), ("jingpintuijian", "精品推荐"),
            ("zipaitoupai", "自拍偷拍"), ("wanghongzhubo", "网红主播"), ("zhifusiwa", "抖阴视频"),
            ("chiguaheiliao", "51吃瓜"), ("91tanhua", "51探花"), ("chengrentoutiao", "成人头条"),
            ("nvshenxuesheng", "女神学生"), ("wangpumen", "网曝门"), ("sipaixiemi", "私拍泄密"),
            ("haijiaoluanlun", "海角乱仑"), ("zuyutandian", "足浴探店"), ("fanchabiao", "反差婊"),
            ("rihanwuma", "日韩无码"), ("zhongwenzimu", "中文字幕"), ("ribenyouma", "日本有码"),
            ("siwameitui", "丝袜美腿"), ("nvyoumingxing", "女优明星"), ("renqishunv", "人妻熟女"),
            ("koujiaoyanshe", "口交颜射"), ("qiangjianluanlun", "强奸乱仑"), ("ribenjingpin", "日本精品"),
            ("duorenqunjiao", "多人群交"), ("dongnanyaAV", "东南亚AV"), ("hanguoyujie", "韩国御姐"),
            ("weimeigangjie", "唯美港姐"), ("taiwanlamei", "台湾辣妹"), ("hanguozhubo", "韩国主播"),
            ("nvtongxingai", "女同xing爱"), ("luolishaonv", "萝莉少女"), ("sanjilunli", "三级伦理"),
            ("oumeijiqing", "欧美激情"), ("yingheshipin", "硬核视频"), ("oumeijingpin", "欧美精品"),
            ("seqingmingxing", "色情明星"), ("katongdongman", "卡通动漫"), ("chengrendongman", "成人动漫"),
            ("juqingdongman", "剧情动漫"), ("jiqingdongman", "激情动漫"), ("madoushipin", "麻豆视频"),
            ("dalushipin", "大陆视频"), ("AImingxing", "AI明星"), ("yazhoushipin", "日本AV"),
            ("yazhoujingpin", "亚洲精品"), ("oumeishipin", "欧美视频")
        ]

    def init(self, extend=""):
        return True

    def isVideoFormat(self, url):
        formats = [".m3u8", ".mp4", ".flv", ".mkv", ".ts", ".avi"]
        return any(f in url.lower() for f in formats)

    def manualVideoCheck(self):
        return False

    def getName(self):
        return "小黄书 xChina"

    def _fetch(self, url, timeout=15):
        for _ in range(3):
            try:
                if self.session:
                    r = self.session.get(url, headers=self.header, timeout=timeout)
                    if r.status_code == 200:
                        r.encoding = r.apparent_encoding or "utf-8"
                        return r.text
                req = urllib.request.Request(url, headers=self.header)
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    raw = resp.read()
                    for cs in ("utf-8", "gbk"):
                        try:
                            return raw.decode(cs)
                        except Exception:
                            continue
                    return raw.decode("utf-8", errors="ignore")
            except Exception:
                time.sleep(0.5)
        return ""

    def _probe_media(self, url):
        """验直链是否真实可用（parse:0 前的门禁）。
        m3u8：读前 1KB，含 #EXTM3U 才算真；mp4：HEAD 200 且
        Content-Type 带 video 才算真。任何异常都算不可用。"""
        u = (url or "").lower()
        try:
            if ".m3u8" in u:
                if self.session:
                    r = self.session.get(url, headers=self.header, timeout=10, stream=True)
                    try:
                        head = next(r.iter_content(1024), b"")
                    finally:
                        r.close()
                    return r.status_code == 200 and b"#EXTM3U" in head
                req = urllib.request.Request(url, headers=self.header)
                with urllib.request.urlopen(req, timeout=10) as resp:
                    return resp.status == 200 and b"#EXTM3U" in resp.read(1024)
            if ".mp4" in u:
                if self.session:
                    r = self.session.head(url, headers=self.header, timeout=10, allow_redirects=True)
                    return r.status_code == 200 and "video" in (r.headers.get("Content-Type") or "").lower()
                req = urllib.request.Request(url, headers=self.header, method="HEAD")
                with urllib.request.urlopen(req, timeout=10) as resp:
                    return resp.status == 200 and "video" in (resp.headers.get("Content-Type") or "").lower()
        except Exception:
            return False
        return False

    def fix_url(self, url):
        if not url:
            return ""
        if url.startswith("//"):
            return "https:" + url
        if url.startswith("/"):
            return self.host + url
        return url

    def clean_text(self, text):
        if not text:
            return ""
        import html as _html
        t = _html.unescape(text)
        t = re.sub(r"<[^>]+>", "", t)
        return re.sub(r"\s+", " ", t).strip()

    def _parse_cards(self, html):
        videos = []
        seen = set()
        pat = re.compile(r'<div class="item video">\s*<a href="(/av/\d+-1-1/)" title="([^"]*)">.*?background-image:url\(\'([^\']+)\'\).*?<div class="tags"><div>([^<]*)</div>', re.S)
        for m in pat.finditer(html or ""):
            try:
                href, title, pic, tag = m.group(1), self.clean_text(m.group(2)), m.group(3), self.clean_text(m.group(4))
                if not href or href in seen or not title:
                    continue
                seen.add(href)
                videos.append({"vod_id": href, "vod_name": title, "vod_pic": pic.split("?")[0], "vod_remarks": tag})
            except Exception:
                continue
        return videos

    def _parse_categories(self, html):
        cats = []
        seen = set()
        for slug, name in re.findall(r'href="/vodtype/([^/]+)/"[^>]*>\s*<div class="sub"><span>([^<]+)</span>', html or ""):
            if slug not in seen:
                seen.add(slug)
                cats.append({"type_id": slug, "type_name": name.strip()})
        for slug, name in re.findall(r'href="/vodtype/([^/]+)/"><span class="tag">([^<]+)</span>', html or ""):
            if slug not in seen:
                seen.add(slug)
                cats.append({"type_id": slug, "type_name": name.strip()})
        if not cats:
            cats = [{"type_id": s, "type_name": n} for s, n in self.categories]
        return cats

    def _play_json(self, html):
        i = (html or "").find("player_data=")
        if i < 0:
            return {}
        s = html.find("{", i)
        if s < 0:
            return {}
        depth = 0
        j = s
        while j < len(html):
            c = html[j]
            if c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    break
            j += 1
        if depth != 0:
            return {}
        try:
            return json.loads(html[s:j + 1])
        except Exception:
            return {}

    def _norm_play_path(self, vid):
        v = (vid or "").strip()
        if v.startswith("http"):
            v = re.sub(r"^https?://[^/]+", "", v)
        if re.fullmatch(r"\d+", v):
            return "/av/%s-1-1/" % v
        if re.match(r"/av/\d+-1-1/", v):
            return v
        m = re.search(r"/av/(\d+)-1-1/", v)
        if m:
            return "/av/%s-1-1/" % m.group(1)
        return v if v.startswith("/") else "/" + v

    def homeContent(self, filter=False):
        html = self._fetch(self.host + "/")
        return {"class": self._parse_categories(html)}

    def homeVideoContent(self):
        html = self._fetch(self.host + "/")
        return {"list": self._parse_cards(html)}

    def categoryContent(self, tid, pg, filter, extend):
        try:
            pg = int(pg)
        except Exception:
            pg = 1
        if pg <= 1:
            url = "%s/vodtype/%s/" % (self.host, tid)
        else:
            url = "%s/vodtype/%s-%d/" % (self.host, tid, pg)
        html = self._fetch(url)
        videos = self._parse_cards(html)
        pages = [int(x) for x in re.findall(r"/vodtype/%s-(\d+)/" % re.escape(tid), html or "")]
        pagecount = max(pages) if pages else 1
        return {"list": videos, "page": pg, "pagecount": pagecount, "limit": len(videos), "total": pagecount * len(videos) if videos else 0}

    def detailContent(self, ids):
        path = self._norm_play_path(ids[0])
        html = self._fetch(self.host + path)
        title = ""
        m = re.search(r"<h1[^>]*>(.*?)</h1>", html or "", re.S)
        if m:
            title = self.clean_text(m.group(1))
        if not title:
            m = re.search(r'<div class="player-section">.*?<div class="left">([^<]+)</div>', html or "", re.S)
            if m:
                title = self.clean_text(m.group(1))
        if not title:
            m = re.search(r"<title>(.*?)</title>", html or "", re.S)
            if m:
                title = self.clean_text(m.group(1)).split("免费播放")[0].strip()
        data = self._play_json(html)
        m3u8 = (data.get("url") or "").replace("\\/", "/")
        pic = ""
        cards = self._parse_cards(html)
        for c in cards:
            if c["vod_id"] == path:
                pic = c["vod_pic"]
                break
        if not pic and m3u8:
            d = re.search(r"/(\d+/[A-Za-z0-9]+/)index\.m3u8", m3u8)
            hosts = re.findall(r"background-image:url\('(https?://[^/]+)/", html or "")
            if d and hosts:
                pic = hosts[0] + "/" + d.group(1) + "1.jpg"
        return {"list": [{"vod_id": path, "vod_name": title or "小黄书", "vod_pic": pic, "vod_play_from": "小黄书", "vod_play_url": "正片$%s" % path}]}

    def searchContent(self, key, quick, pg="1"):
        try:
            pg = int(pg)
        except Exception:
            pg = 1
        # 站方搜索翻页模板缺失（500 明说模板文件不存在:vod\search_ajax.html），
        # 站内分页链接 /vodsearch/{kw}----------N---/ 全回 500，?page= 也 500，
        # ?p=/?pg= 与 -------------N.html?wd= 被忽略、回的仍是第 1 页内容，
        # 故搜索只有第 1 页可用，pagecount 固定 1。
        if pg > 1:
            return {"list": [], "page": pg, "pagecount": 1, "limit": 0, "total": 0}
        url = "%s/vodsearch/-------------.html?wd=%s" % (self.host, urllib.parse.quote(str(key)))
        html = self._fetch(url)
        videos = self._parse_cards(html)
        return {"list": videos, "page": pg, "pagecount": 1, "limit": len(videos), "total": len(videos)}

    def playerContent(self, flag, id, vipFlags):
        path = self._norm_play_path(id)
        page_url = self.host + path
        html = self._fetch(page_url)
        data = self._play_json(html)
        url = (data.get("url") or "").replace("\\/", "/")
        if not url or ".m3u8" not in url:
            m = re.search(r'(https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*)', html or "")
            if m:
                url = m.group(1)
        if url and self._probe_media(url):
            return {"parse": 0, "url": url, "header": ""}
        # 无地址或探针不过：回 parse:1 详情页兜底，永不回 parse:0 空 url
        return {"parse": 1, "url": page_url, "header": ""}
