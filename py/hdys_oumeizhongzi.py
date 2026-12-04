# coding=utf-8
# 欧美中字 - 花都影视（优化版）
# 分类：/vodshow/oumeizhongzi-----------.html
# 分页：/vodshow/oumeizhongzi--------N---.html
# 详情：/voddetail{ID}.html
# 播放：/vodplay/{ID}-{线路}-{集数}.html
# 优化点：
#   1. 多域名自动探测
#   2. 正常分页（不再把每页拆成独立分类）
#   3. playerContent 优先解析 player_aaaa / ArtPlayer / 直链 m3u8|mp4
#   4. 修复 UA、去广告过滤、详情字段
import re, html, time, json, urllib.parse, requests
from base.spider import Spider

_AD_WORDS = [
    "广告", "棋牌", "赌场", "博彩", "澳门", "葡京", "开元", "注册送",
    "好色直播", "蜜桃视频", "casino", "betting", "1xbet", "bet365",
    "sex chat", "sexchat", "live chat", "dating", "meet girls",
]
_AD_HOSTS = [
    "doubleclick", "googlesyndication", "adservice", "popads", "propeller",
    "exoclick", "trafficjunky", "adsterra", "hm7435t", "hm7435t.vip",
]
_BAD_URLS = [".invalid", ".example", ".test", ".localhost"]

# 候选域名（按优先级）
_DOMAIN_LIST = [
    "https://223r4e.hdys.net",
    "https://hua.hdys.net",
    "https://www.hdys.net",
    "https://hdys.net",
]

_CAT_PATH = "/vodshow/oumeizhongzi-----------.html"
_PAGE_LIMIT = 40
_FALLBACK_PAGECOUNT = 40   # 站点大概 38~40 页，取稍大一点

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/129.0.0.0 Safari/537.36"
)
MOBILE_UA = (
    "Mozilla/5.0 (Linux; Android 13; Pixel 7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Mobile Safari/537.36"
)


class Spider(Spider):
    def getName(self):
        return "欧美中字"

    def init(self, extend=""):
        self.session = requests.Session()
        self.cache = {}
        self.headers = {
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        }
        self.mheaders = {
            "User-Agent": MOBILE_UA,
            "Referer": "",
        }
        self.host = self._pick_domain()
        self.headers["Referer"] = self.host + "/"
        self.mheaders["Referer"] = self.host + "/"
        self._apply_extend(extend)
        return True

    # ---------- 基础工具 ----------
    def _apply_extend(self, extend):
        if not extend:
            return
        s = str(extend).strip()
        if s.startswith("cookie="):
            s = s[len("cookie="):]
        # 支持直接传 host
        if s.startswith("http"):
            self.host = s.rstrip("/")
            self.headers["Referer"] = self.host + "/"
            self.mheaders["Referer"] = self.host + "/"
            return
        for part in s.split(";"):
            part = part.strip()
            if "=" not in part:
                continue
            k, v = part.split("=", 1)
            k, v = k.strip(), v.strip()
            if not k:
                continue
            try:
                self.session.cookies.set(k, v, domain=".hdys.net")
            except Exception:
                pass

    def _get(self, url, use_cache=True):
        url = self._fix(url)
        if use_cache and url in self.cache:
            return self.cache[url]
        text = ""
        for _ in range(2):
            try:
                r = self.session.get(
                    url, headers=self.headers, timeout=12,
                    verify=False, allow_redirects=True,
                )
                r.encoding = "utf-8"
                text = r.text or ""
                if r.status_code in (403, 503) or len(text) < 80:
                    text = ""
                    time.sleep(0.8)
                    continue
                break
            except Exception:
                text = ""
                time.sleep(0.8)
        if text and use_cache:
            self.cache[url] = text
        return text

    def _fix(self, u):
        if not u:
            return ""
        u = str(u).strip()
        if u.startswith("//"):
            return "https:" + u
        if u.startswith("/"):
            return self.host.rstrip("/") + u
        return u

    def _ok_page(self, url):
        t = self._get(url, use_cache=False)
        return len(t) > 300 and any(
            x in t for x in ("花都影视", "欧美中字", "oumeizhongzi", "voddetail")
        )

    def _pick_domain(self):
        for d in _DOMAIN_LIST:
            if self._ok_page(d + "/"):
                return d.rstrip("/")
        return _DOMAIN_LIST[0].rstrip("/")

    def _txt(self, s):
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+", "", html.unescape(s or ""))).strip()

    def _is_ad(self, s):
        if not s:
            return False
        low = s.lower()
        return any(w in low for w in _AD_WORDS) or any(h in low for h in _AD_HOSTS)

    def _is_bad_url(self, s):
        if not s:
            return True
        low = s.lower()
        return any(w in low for w in _BAD_URLS)

    def _pic(self, s):
        for k in ("data-src", "data-original", "data-lazy-src", "src"):
            m = re.search(r'<img[^>]+%s=["\']([^"\']+)' % k, s or "")
            if m:
                u = m.group(1).strip()
                if u and not any(x in u.lower() for x in ("blank", "loading", "default", "placeholder")):
                    return self._fix(u)
        m = re.search(r'(https?://[^\s"\'<>]+\.(?:jpg|jpeg|png|webp)(?:\?[^\s"\'<>]*)?)', s or "")
        return self._fix(m.group(1)) if m else ""

    # ---------- 列表解析 ----------
    def _videos(self, text):
        out, seen = [], set()
        for m in re.finditer(r'href=["\']([^"\']*?/voddetail(\d+)\.html)["\']', text or ""):
            raw_href, vid = m.group(1), m.group(2)
            href = self._fix(raw_href)
            if href in seen:
                continue
            window = text[max(0, m.start() - 1800): m.start() + 1800]
            names, pic = [], ""
            for am in re.finditer(
                r'(<a[^>]*href=["\']' + re.escape(raw_href) + r'["\'][^>]*>)([\s\S]*?)</a>',
                text,
            ):
                tag, inner = am.group(1), am.group(2)
                tm = re.search(r'title=["\']([^"\']+)["\']', tag)
                if tm:
                    names.append(tm.group(1).strip())
                alt = re.search(r'alt=["\']([^"\']+)["\']', inner)
                if alt:
                    names.append(alt.group(1).strip())
                t = self._txt(inner)
                if t and len(t) > 1:
                    names.append(t)
                if not pic:
                    pic = self._pic(tag + inner)
            if not pic:
                pic = self._pic(window)
            name = max(names, key=len) if names else ""
            name = re.sub(r"\s+", " ", name).strip()
            if not name or len(name) < 2:
                continue
            if self._is_ad(href + " " + name):
                continue
            if not pic:
                continue
            if self._is_ad(pic) or self._is_bad_url(pic):
                continue
            # 只接受站内或已知图床
            if not any(x in pic for x in ("7976.top", "hdys.net", "hdys", "upload/vod")):
                continue
            seen.add(href)
            txt_window = re.sub(r"<img[^>]+", "", text[m.start(): m.start() + 1600])
            dm = re.search(r"(\d{1,2}:\d{2}:\d{2})", txt_window)
            remark = dm.group(1) if dm else ""
            out.append({
                "vod_id": href,
                "vod_name": name,
                "vod_pic": pic,
                "vod_remarks": remark,
            })
        return out

    def _cat_url(self, pg):
        pg = int(pg or 1)
        if pg <= 1:
            return self.host.rstrip("/") + _CAT_PATH
        return self.host.rstrip("/") + "/vodshow/oumeizhongzi--------%d---.html" % pg

    def _detect_pagecount(self, text):
        # 从分页栏猜总页数
        nums = re.findall(r"oumeizhongzi--------(\d+)---", text or "")
        if nums:
            try:
                return max(int(x) for x in nums)
            except Exception:
                pass
        m = re.search(r"共\s*(\d+)\s*页", text or "")
        if m:
            return int(m.group(1))
        return _FALLBACK_PAGECOUNT

    # ---------- 接口 ----------
    def homeContent(self, filter=False):
        return {
            "class": [{"type_id": "oumeizhongzi", "type_name": "欧美中字"}],
            "list": [],
            "filters": {},
        }

    def homeVideoContent(self):
        text = self._get(self._cat_url(1))
        return {"list": self._videos(text)[:_PAGE_LIMIT]}

    def categoryContent(self, tid, pg=1, filter=False, extend=None):
        try:
            page = int(pg or 1)
        except Exception:
            page = 1
        if page < 1:
            page = 1
        text = self._get(self._cat_url(page))
        lst = self._videos(text)
        pagecount = self._detect_pagecount(text)
        return {
            "page": page,
            "pagecount": pagecount,
            "limit": _PAGE_LIMIT,
            "total": pagecount * _PAGE_LIMIT,
            "list": lst,
        }

    def detailContent(self, ids):
        did = self._fix(ids[0] if isinstance(ids, (list, tuple)) else ids)
        text = html.unescape(self._get(did))
        if not text:
            return {"list": []}

        name = ""
        hm = re.search(r"<h1[^>]*>([\s\S]*?)</h1>", text)
        if hm:
            name = self._txt(hm.group(1))
        if not name:
            m = re.search(r"<title>([\s\S]*?)</title>", text)
            if m:
                name = self._txt(m.group(1))
                for junk in ("详情介绍", "-欧美中字", "-欧美", "-花都影视", "-花都资源"):
                    name = name.replace(junk, "")
                name = name.strip(" -")

        pic = self._pic(text)
        if self._is_ad(pic):
            pic = ""

        actor = ""
        am = re.search(r"演员[：:]\s*([^<\n]{2,200})", self._txt(text))
        if am:
            actor = re.split(r"时长|分类|日期|类别|播放|简介", am.group(1))[0].strip()

        dur = ""
        dm = re.search(r"(\d{1,2}:\d{2}:\d{2})", text)
        if dm:
            dur = dm.group(1)

        year = ""
        ym = re.search(r"(20\d{2})", text)
        if ym:
            year = ym.group(1)

        tags = " ".join(dict.fromkeys(
            html.unescape(x).strip()
            for x in re.findall(r'/vodsearch/[^"\']+["\'][^>]*>([^<]+)</a>', text)
            if x and not self._is_ad(x)
        ))

        content = ""
        cm = re.search(
            r'<meta[^>]+(?:name|property)=["\'](?:description|og:description)["\'][^>]+content=["\']([^"\']+)["\']',
            text,
        )
        if cm:
            content = html.unescape(cm.group(1)).strip()

        # 播放线路
        plays = {}
        for raw, vid, line, ep in re.findall(
            r'href=["\']([^"\']*?/vodplay/(\d+)-(\d+)-(\d+)\.html)["\']', text
        ):
            plays.setdefault(line, []).append((ep, self._fix(raw)))
        if not plays:
            m = re.search(r"/voddetail(\d+)\.html", did)
            if m:
                plays = {"1": [("1", self._fix("/vodplay/%s-1-1.html" % m.group(1)))]}

        play_from, play_url = [], []
        for line in sorted(plays, key=lambda x: int(x) if str(x).isdigit() else 0):
            eps = sorted(plays[line], key=lambda x: int(x[0]) if str(x[0]).isdigit() else 0)
            play_from.append("线路%s" % line)
            play_url.append("#".join(["第%s集$%s" % (ep, u) for ep, u in eps]))

        return {
            "list": [{
                "vod_id": did,
                "vod_name": name or "未知",
                "vod_pic": pic,
                "vod_director": "",
                "vod_actor": actor,
                "vod_remarks": dur,
                "vod_year": year,
                "vod_area": "欧美",
                "vod_tag": tags,
                "vod_content": content or name,
                "vod_play_from": "$$$".join(play_from) or "线路1",
                "vod_play_url": "$$$".join(play_url) or "",
            }]
        }

    def searchContent(self, key, quick, pg="1"):
        return self.searchContentPage(key, quick, pg)

    def searchContentPage(self, key, quick, pg="1"):
        try:
            page = int(pg or 1)
        except Exception:
            page = 1
        key = str(key or "").strip()
        if not key:
            return {"list": [], "page": page, "pagecount": 1, "limit": _PAGE_LIMIT, "total": 0}
        url = self.host.rstrip("/") + "/vodsearch/-------------.html?wd=" + urllib.parse.quote(key)
        if page > 1:
            url = self.host.rstrip("/") + "/vodsearch/%s----------%d---.html" % (
                urllib.parse.quote(key), page
            )
        text = self._get(url)
        out = self._videos(text)
        total = 0
        tm = re.search(r"查找到[^0-9]*(\d+)\s*个结果", text or "")
        if tm:
            total = int(tm.group(1))
        pagecount = 1
        pm = re.search(r"当前第\s*\d+\s*/\s*(\d+)\s*页", text or "")
        if pm:
            pagecount = int(pm.group(1))
        return {
            "list": out,
            "page": page,
            "pagecount": pagecount,
            "limit": _PAGE_LIMIT,
            "total": total,
        }

    # ---------- 播放（核心优化） ----------
    def _extract_play_url(self, text):
        """从播放页尽量抠出真正的 m3u8/mp4，返回 (url, parse)"""
        if not text:
            return "", 1

        # 1) MacCMS 经典 player_aaaa = {...}
        m = re.search(r"player_aaaa\s*=\s*(\{[\s\S]*?\})\s*;", text)
        if m:
            try:
                j = json.loads(m.group(1))
                u = (j.get("url") or j.get("url_next") or "").strip()
                if u and not self._is_ad(u) and not self._is_bad_url(u):
                    u = self._fix(html.unescape(u))
                    if u.startswith("http"):
                        if any(ext in u.lower() for ext in (".m3u8", ".mp4", ".flv", ".mkv")):
                            return u, 0
                        # 可能是嵌套播放页
                        return u, 1
            except Exception:
                pass

        # 2) 各种常见直链正则（按优先级）
        patterns = [
            r'(https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*)',
            r'(https?://[^\s"\'<>]+\.mp4[^\s"\'<>]*)',
            r'["\'](https?://[^"\']+\.m3u8[^"\']*)["\']',
            r'["\'](https?://[^"\']+\.mp4[^"\']*)["\']',
            r'file\s*[:=]\s*["\']([^"\']+\.(?:m3u8|mp4)[^"\']*)["\']',
            r'(?:url|video_url|play_url|src)\s*[:=]\s*["\']([^"\']+\.(?:m3u8|mp4)[^"\']*)["\']',
            r'<source[^>]+src=["\']([^"\']+)["\']',
            r'<video[^>]+src=["\']([^"\']+)["\']',
        ]
        for pat in patterns:
            for mm in re.finditer(pat, text, re.I):
                u = self._fix(html.unescape(mm.group(1)).strip())
                if not u.startswith("http"):
                    continue
                if self._is_ad(u) or self._is_bad_url(u):
                    continue
                low = u.lower()
                if any(ext in low for ext in (".m3u8", ".mp4", ".flv", ".mkv")):
                    return u, 0

        # 3) iframe（跳过广告域名）
        for mm in re.finditer(r'<iframe[^>]+src=["\']([^"\']+)["\']', text, re.I):
            u = self._fix(html.unescape(mm.group(1)).strip())
            if not u.startswith("http"):
                continue
            if self._is_ad(u) or self._is_bad_url(u):
                continue
            # 明显是播放器页就交给嗅探
            return u, 1

        return "", 1

    def playerContent(self, flag, id, vipFlags=None):
        raw = str(id or "").strip().split("$")[-1]
        did = self._fix(raw)
        headers = dict(self.mheaders)
        headers["Referer"] = self.host + "/"

        # 已经是直链
        low = did.lower()
        if did.startswith("http") and any(ext in low for ext in (".m3u8", ".mp4", ".flv", ".mkv")):
            if not self._is_ad(did) and not self._is_bad_url(did):
                return {"parse": 0, "playUrl": "", "url": did, "header": headers}

        text = self._get(did)
        url, parse = self._extract_play_url(text)
        if url:
            return {"parse": parse, "playUrl": "", "url": url, "header": headers}

        # 最后兜底：把播放页地址交给播放器嗅探
        return {"parse": 1, "playUrl": "", "url": did, "header": headers}
