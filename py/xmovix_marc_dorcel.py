# coding=utf-8
import re, html, time, requests, urllib.parse
from base.spider import Spider

# 只做这一个分类：Marc Dorcel
# 分类地址：https://xmovix.net/en/movies/marc_dorcel/
# 实测重定向到 https://m.xmovix.net/en/movies/marc_dorcel/
# 每页 24 条，共 36 页，分页：/en/movies/marc_dorcel/page/<页码>/
# 详情链接：/en/movies/<画质>/<数字ID>-<标题>.html，如 /en/movies/hd-720p/11197-thr3e-12.html
# 封面：https://xmovix.net/uploads/posts/<年-月>/<标题>.webp，如 /uploads/posts/2026-01/thr3e-12.webp
# 播放按钮是纯文本、无 href，实测未看到真实播放器地址，playerContent 先尝试
# 从页面里找 iframe / video / m3u8，找不到就 parse=1 交给播放器打开详情页
# 去广告：列表只取站内 /en/movies/ 链接，再过滤广告词和外站封面/外站播放地址
# 人机验证规则（实测结论，先说清楚）：
# - requests 爬虫解不了 Cloudflare Turnstile，那是浏览器里跑 JS、真人点复选框的验证，
#   文件里加几行规则绕不过它，硬写“绕过”也是假的。
# - 能做的只有：1) 识别验证页，不把它当成正常页面缓存/解析；
#   2) 跳过 Player 2（实测 Player 2 就是挂 Cloudflare 的那个，点了 4 次验证都重置），
#   只用 Player 1 / 3 / 4（实测是不带验证的 HTML5 / 原生播放器）；
#   3) 浏览器 UA + 完整浏览器请求头，降低被当成机器人的概率；
#   4) 支持手动传 cookie：你在浏览器里通过验证后，把 cf_clearance 填到 extend 里，
#   格式：cookie=cf_clearance=xxx; _cfuvid=yyy，Spider 会带上它请求；
#   5) 一旦撞上验证页，不返回假地址，parse=1 交回播放器，让你在播放器的网页里
#   亲自点一次验证，过了之后再播。
_AD_WORDS = ["广告", "棋牌", "赌场", "博彩", "澳门", "葡京", "开元", "注册送", "好色直播", "casino", "betting", "1xbet", "bet365", "sex chat", "sexchat", "live chat", "dating", "meet girls"]
_AD_HOSTS = ["doubleclick", "googlesyndication", "adservice", "popads", "propeller", "exoclick", "trafficjunky", "adsterra", "apple-mac-token", "missing-rgappleonbillinghelp"]
# 人机验证只认真正的验证页，不要一见 "cloudflare" 就丢掉整页：
# 正常页面里到处都有 Cloudflare 的脚本 / CDN 引用，之前就是因为这个误判，
# 把正常分类页当成验证页丢了，TVBox 里就显示“没有影片”。
_CF_WORDS = ["just a moment", "attention required", "please verify you are human", "verify you are human", "请验证您是真人", "turnstile", "challenges.cloudflare.com", "cf-challenge", "checking your browser"]
# 用户 2026-12-01 23:44 给的 Thr3e 12 完整页面源码里，4 个播放器是这样对应的
# （按页面里 .fplay 区块的顺序，也是 Watch | Player 1-4 的顺序）：
# Player 1 = #video2_container = filmcdm.top/e/<id>，用户抓到的 m3u8 就是它出的
# Player 2 = #video3_container = playmogo.com/e/<id>
# Player 3 = #video_container  = morencius.com/embed/<id>，但有的片子后面没有 ID（如 Impulses 5），这时这条就是死的
# Player 4 = #trailer_container = voe.sx/e/<id>，云端实测播起来过；有的片子换成 s2.filmcdn.top/e/<id>（如 Impulses 5）
# 嵌套地址不在 <iframe> 里，而在点击才执行的 JS 里：s2.src = "https://.../e/..."
# 所以爬虫要从 JS 里按容器名取嵌套地址，再 parse=1 交回播放器嗅探，
# 不能只找页面上现成的 <iframe>，否则只能拿到 Player 1 那一个
_PLAYER_CONTAINER = {"Player 1": "video2_container", "Player 2": "video3_container", "Player 3": "video_container", "Player 4": "trailer_container"}
_PLAYER_ORDER = ["Player 1", "Player 4", "Player 3", "Player 2"]
# 用户 2026-12-01 23:32 在电脑上抓到的 Player 1 真实地址（Thr3e 12，详情 ID 11197）
# 格式：filmcdm.top/stream/<token>/<hash>/<过期时间戳>/<文件ID>/master.m3u8
# 这条链接里的过期时间戳是 1796182059 = 2026-12-02 11:27，过期后自动不用，不再返回假地址
_KNOWN_M3U8 = {"11197": "https://filmcdm.top/stream/gJy3A9dbTH7T0r2ZZ5Kqqg/kjhhiuahiuhgihdf/1796182059/13508003/master.m3u8"}
_BAD_URLS = [".invalid", ".example", ".test", ".localhost", "yingxia.invalid", "files.yingxia"]
_CAT = "/en/movies/marc_dorcel/"
pub_urls = ["https://xmovix.net", "https://hd.xmovix.net"]
domain_list = ["https://m.xmovix.net/", "https://xmovix.net/"]

class Spider(Spider):
    def getName(self): return "Marc Dorcel"
    def init(self, extend=""):
        self.ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36 Edg/129.0.0.0"
        self.session = requests.Session()
        self.cache = {}
        self.headers = {"User-Agent": self.ua, "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8", "Accept-Language": "en-US,en;q=0.9", "Referer": "https://m.xmovix.net/"}
        self.host = self._domain()
        self.headers["Referer"] = self.host
        self.mheaders = {"User-Agent": "Linux; Android 12; Pixel 3 XL) AppleWebKit/537.36 Chrome/98.0.4758.101 Mobile Safari/537.36"}
        # 直接分成 36 个分类，一页一个分类：点“第 20 页”就进第 20 页的 24 部，
        # 不再在列表里加“下一页”假条目（那条目没有真预览图，App 也不认）
        self.fallback = [{"type_id": _CAT, "type_name": "Marc Dorcel 第1页"}] + [{"type_id": _CAT + "page/%d/" % n, "type_name": "Marc Dorcel 第%d页" % n} for n in range(2, 37)]
        self._apply_extend(extend)
    def _apply_extend(self, extend):
        # extend 里传 cookie=cf_clearance=xxx; _cfuvid=yyy，或直接传 cf_clearance=xxx
        if not extend: return
        s = str(extend).strip()
        if s.startswith("cookie="): s = s[len("cookie="):]
        for part in s.split(";"):
            part = part.strip()
            if "=" in part:
                k, v = part.split("=", 1)
                k, v = k.strip(), v.strip()
                if k in ("cf_clearance", "_cfuvid", "cf_chl_rc_ni", "PHPSESSID", "dle_user_id", "dle_password"):
                    try: self.session.cookies.set(k, v, domain=".xmovix.net")
                    except Exception: pass
    def _is_cf(self, text):
        if not text: return False
        low = text.lower()
        return any(w in low for w in _CF_WORDS)
    def _get(self, url):
        if url in self.cache: return self.cache[url]
        text = ""
        for attempt in range(2):
            try:
                r = self.session.get(url, headers=self.headers, timeout=10, verify=False, allow_redirects=True)
                r.encoding = "utf-8"
                text = r.text or ""
                # 403 / 503 + 验证页：不缓存、不当成正常页面，再等一下重试一次
                if r.status_code in (403, 503) or self._is_cf(text):
                    text = ""
                    time.sleep(1)
                    continue
                break
            except Exception:
                text = ""
                time.sleep(1)
                continue
        # 只有正常页面才缓存，验证页/空页不缓存，下次再试
        if text and not self._is_cf(text):
            self.cache[url] = text
        return text
    def _post(self, url, data):
        try:
            r = self.session.post(url, data=data, headers=self.headers, timeout=10, verify=False, allow_redirects=True)
            r.encoding = "utf-8"
            text = r.text or ""
            return "" if self._is_cf(text) else text
        except Exception:
            return ""
    def _fix(self, u):
        if not u: return ""
        if u.startswith("//"): return "https:" + u
        if u.startswith("/"): return self.host.rstrip("/") + u
        return u
    def _ok(self, u):
        t = self._get(u if u.endswith("/") else u + "/")
        return len(t) > 200 and any(x in t for x in ["xmovix", "XmoviX", "Marc Dorcel", "/en/movies/marc_dorcel/"])
    def _domain(self):
        for u in domain_list:
            if self._ok(u): return u
        return domain_list[0]
    def _mid(self, text, a, b):
        i = text.find(a)
        if i < 0: return ""
        j = text.find(b, i + len(a))
        return "" if j < 0 else text[i + len(a):j].replace("\\", "")
    def _txt(self, s):
        return re.sub(r'\s+', " ", re.sub(r'<[^>]+>', "", html.unescape(s))).strip()
    def _is_ad(self, s):
        if not s: return False
        low = s.lower()
        return any(w in low for w in _AD_WORDS) or any(h in low for h in _AD_HOSTS)
    def _is_bad_url(self, s):
        # .invalid 是保留域名，永远解析不出来，页面里出现就是占位假地址
        if not s: return True
        low = s.lower()
        if any(w in low for w in _BAD_URLS): return True
        # 嵌套地址后面没有影片 ID（如 morencius.com/embed/，Impulses 5 的 Player 3 就是这样），点开也是空页
        path = low.split("?", 1)[0].rstrip("/")
        return path.endswith("/embed") or path.endswith("/e")
    def _pic(self, s):
        for k in ["data-src", "data-original", "data-lazy-src", "src"]:
            m = re.search(r'<img[^>]+%s=["\']([^"\']+)' % k, s)
            if m:
                u = m.group(1).strip()
                if u and "blank" not in u.lower() and "loading" not in u.lower() and "default" not in u.lower():
                    return self._fix(u)
        m = re.search(r'(https?://[^\s"\'<>]+\.(?:webp|jpg|jpeg|png))', s)
        return self._fix(m.group(1)) if m else ""
    def _videos(self, text):
        # 之前的问题：只在同一个 <a> 里找标题+封面，真实站是封面一个链接、标题另一个链接，
        # 封面链接里没有文字、标题链接里没有图，两个都对不上就整页空白。
        # 现在改成：先找所有影片链接，再在链接前后 1500 字符里找标题和封面。
        out, seen = [], set()
        for m in re.finditer(r'href=["\']([^"\']*?/movies/[^"\']+\.html)["\']', text):
            raw_href = m.group(1)
            href = self._fix(raw_href)
            if href in seen: continue
            window = text[max(0, m.start() - 1500):m.start() + 1500]
            names, pic = [], ""
            for am in re.finditer(r'(<a[^>]*href=["\']' + re.escape(raw_href) + r'["\'][^>]*>)([\s\S]*?)</a>', text):
                tag, inner = am.group(1), am.group(2)
                tm = re.search(r'title=["\']([^"\']+)["\']', tag)
                if tm: names.append(tm.group(1).strip())
                alt = re.search(r'alt=["\']([^"\']+)["\']', inner)
                if alt: names.append(alt.group(1).strip())
                t = self._txt(inner)
                if t: names.append(t)
                if not pic: pic = self._pic(tag + inner)
            if not pic: pic = self._pic(window)
            # 标题取最长的那个，封面链接里的空标题、短的“Watch”之类会被长标题盖掉
            # 站方列表标题就是完整英文片名（实测无截断/省略号），但撇号是 &#039; 实体，要解码
            name = max(names, key=len) if names else ""
            name = html.unescape(name).replace("\\'", "'")
            name = re.sub(r'\s+', " ", name).strip()
            if not name or len(name) < 2: continue
            if self._is_ad(href + name): continue
            if not pic: continue
            if self._is_ad(pic) or self._is_bad_url(pic) or "xmovix.net" not in pic: continue
            seen.add(href)
            txt_window = re.sub(r'<img[^>]+>', '', window)
            rm = re.search(r'(20\d\d)', txt_window)
            remark = rm.group(1) if rm else ""
            if "1080" in txt_window or "Full HD" in txt_window: remark = (remark + " Full HD").strip()
            elif "720" in txt_window or re.search(r'\bHD\b', txt_window): remark = (remark + " HD").strip()
            out.append({"vod_id": href, "vod_name": name, "vod_pic": pic, "vod_remarks": remark})
        return out
    def _cat_url(self, pg):
        base = self._fix(_CAT)
        return base if pg <= 1 else base + "page/%d/" % pg
    def _cat_text(self, pg):
        # m 站拿不到内容就换桌面站再试一次，避免整页空白
        text = self._get(self._cat_url(pg))
        if self._videos(text): return text
        alt = "https://xmovix.net" + _CAT + ("page/%d/" % pg if pg > 1 else "")
        alt_text = self._get(alt)
        return alt_text if self._videos(alt_text) else text
    def _page_items(self, items, pg):
        # 手动翻页入口：列表最下面加“下一页”，第 1 页起，第 36 页不加；第 2 页起再加“上一页”
        # TVBox 的列表项点开是详情页，所以“下一页”点开后是一个详情页，
        # 选集里就是下一页的 24 部片子，点哪部播哪部
        out = list(items)
        pic = items[0]["vod_pic"] if items else ""
        if pg > 1:
            out.insert(0, {"vod_id": self._cat_url(pg - 1), "vod_name": "◀ 上一页（第 %d/36 页）" % (pg - 1), "vod_pic": pic, "vod_remarks": "上一页"})
        if pg < 36:
            out.append({"vod_id": self._cat_url(pg + 1), "vod_name": "下一页 ▶（第 %d/36 页）" % (pg + 1), "vod_pic": pic, "vod_remarks": "下一页"})
        # 跳转：列表里不能输数字，所以直接给几个常用页，点一下就到那一页
        for p in (10, 20, 30, 36):
            if p != pg and p != pg + 1:
                out.append({"vod_id": self._cat_url(p), "vod_name": "跳到第 %d/36 页 ▶" % p, "vod_pic": pic, "vod_remarks": "跳转"})
        return out
    def homeContent(self, filter):
        # 只做 Marc Dorcel 一个分类，首页直接给这个分类的第一页，24 部，不加翻页条目
        return {"class": self.fallback, "list": self._videos(self._cat_text(1)), "filters": {}}
    def homeVideoContent(self):
        return {"list": self._videos(self._cat_text(1))}
    def categoryContent(self, cid, pg, filter, ext):
        # 分类就是页码：cid 是 /en/movies/marc_dorcel/ 就是第 1 页，
        # /en/movies/marc_dorcel/page/20/ 就是第 20 页；pg 参数也认，cid 优先
        pg = int(pg or 1)
        m = re.search(r'/page/(\d+)/', str(cid or ""))
        if m: pg = int(m.group(1))
        text = self._cat_text(pg)
        return {"page": pg, "pagecount": 36, "limit": 24, "total": 864, "list": self._videos(text)}
    def detailContent(self, ids):
        raw = str(ids[0])
        # 点“下一页/上一页/跳转”进来的：详情页的选集就是那一页的 24 部片子，点片名直接播
        # 翻页项的 ID 现在是真分类页地址（https://.../marc_dorcel/page/2/），App 才会给它加载预览图；
        # 旧的 nextpage:// 也还认
        pg = 0
        if raw.startswith(("nextpage://", "prevpage://")):
            pg = int(raw.split("://", 1)[1] or 1)
        elif "/en/movies/marc_dorcel" in raw:
            m = re.search(r'/page/(\d+)/', raw)
            pg = int(m.group(1)) if m else 1
        if pg:
            items = self._videos(self._cat_text(pg))
            play_url = "#".join(["%s$%s" % (x["vod_name"], x["vod_id"]) for x in items])
            return {"list": [{"vod_id": raw, "vod_name": "Marc Dorcel 第 %d/36 页" % pg, "vod_pic": items[0]["vod_pic"] if items else "", "vod_remarks": "每页 24 个，共 36 页", "vod_content": "点下面选集里的片名直接播。", "vod_play_from": "Marc Dorcel 第 %d 页" % pg, "vod_play_url": play_url}]}
        did = self._fix(ids[0])
        text = html.unescape(self._get(did))
        # 完整英文片名来源：<title>/og:title 是「片名 (年份, 画质) Porn Movie online」，
        # h1 是「片名watch online」粘连的（实测），所以优先 title 清洗，h1 只兜底并剥后缀
        name = ""
        m = re.search(r'<title>([\s\S]*?)</title>', text)
        if m:
            name = self._txt(m.group(1))
            name = re.sub(r'\s*\(\d{4}[^)]*\)\s*Porn Movie online\s*$', "", name)
            name = re.sub(r'\s*Porn Movie online\s*$', "", name).strip()
        if not name:
            hm = re.search(r'<h1[^>]*>([\s\S]*?)</h1>', text)
            if hm: name = re.sub(r'\s*watch online\s*$', "", self._txt(hm.group(1)), flags=re.I).strip()
        name = html.unescape(name).replace("\\'", "'")
        pic = self._pic(text)
        if self._is_ad(pic): pic = ""
        content = ""
        m = re.search(r'<meta[^>]+(?:name|property)=["\'](?:description|og:description)["\'][^>]+content=["\']([^"\']+)["\']', text)
        if m: content = html.unescape(m.group(1)).strip()
        year, area = "", ""
        ym = re.search(r'(20\d\d)\s*[•·]\s*([A-Za-z]+)', text)
        if ym: year, area = ym.group(1), ym.group(2)
        if not year:
            ym = re.search(r'(20\d\d)', text)
            if ym: year = ym.group(1)
        dur = ""
        dm = re.search(r'(\d{1,2}:\d{2}:\d{2})', text)
        if dm: dur = dm.group(1)
        director = " ".join(dict.fromkeys([html.unescape(x).strip() for x in re.findall(r'/watch/director/[^"\']+["\'][^>]*>([^<]+)</a>', text)]))
        actor = " ".join(dict.fromkeys([html.unescape(x).strip() for x in re.findall(r'/watch/name/[^"\']+["\'][^>]*>([^<]+)</a>', text)]))
        tags = " ".join(dict.fromkeys([html.unescape(x).strip() for x in re.findall(r'/tags/[^"\']+["\'][^>]*>([^<]+)</a>', text)]))
        remarks = " ".join([x for x in [year, area, dur, "Full HD" if "1080" in text or "Full HD" in text else "HD" if "720" in text else ""] if x])
        return {"list": [{"vod_id": did, "vod_name": name, "vod_pic": pic, "vod_director": director, "vod_actor": actor, "vod_remarks": remarks, "vod_year": year, "vod_area": area, "vod_tag": tags, "vod_content": content or name, "vod_play_from": "Marc Dorcel", "vod_play_url": "#".join(["%s$%s" % (p, did) for p in _PLAYER_ORDER])}]}
    def searchContentPage(self, key, quick, pg):
        pg = int(pg or 1)
        # 站搜 POST 到 m 站根目录会被 302 到桌面站，参数丢了就只剩首页；直接 POST 到桌面站的搜索地址
        base = self.host.replace("://m.", "://")
        url = base.rstrip("/") + "/index.php?do=search&subaction=search"
        text = self._post(url, {"do": "search", "subaction": "search", "story": key, "search_start": pg - 1, "result_from": (pg - 1) * 24 + 1})
        # 只保留 Marc Dorcel 的：详情页里出现 Marc Dorcel 的才留
        out = []
        for item in self._videos(text):
            if "Marc Dorcel" in self._get(item["vod_id"]):
                out.append(item)
        return {"list": out, "page": pg, "pagecount": 9999, "limit": 24, "total": 999999}
    def searchContent(self, key, quick, pg="1"):
        return self.searchContentPage(key, quick, pg)
    def _players(self, text):
        # 容器名 -> 嵌套地址：先找点击 JS 里的 s2.src，再找已内嵌的 <iframe src>
        out = {}
        for cont, u in re.findall(r"one\('click',\s*'#([A-Za-z0-9_]+)'[\s\S]{0,600}?s2\.src\s*=\s*[\"']([^\"']+)[\"']", text):
            if u.startswith("http") and not self._is_ad(u) and not self._is_bad_url(u):
                out[cont] = u
        for cont, u in re.findall(r'<div[^>]+id=["\']([A-Za-z0-9_]+)["\'][^>]*>[\s\S]{0,800}?<iframe[^>]+src=["\']([^"\']+)["\']', text):
            if u.startswith("http") and not self._is_ad(u) and not self._is_bad_url(u):
                out.setdefault(cont, u)
        return out
    def playerContent(self, flag, id, vipFlags):
        did = self._fix(str(id).strip().split("$")[-1])
        # 已知地址：先看是不是用户抓过的那部，过期时间戳过了就不用
        for vid, u in _KNOWN_M3U8.items():
            if vid in did and ("1" in str(flag) or not flag):
                tm = re.search(r'/(\d{10})/', u)
                if not tm or int(tm.group(1)) > int(time.time()):
                    return {"parse": 0, "playUrl": "", "url": u, "header": getattr(self, "mheaders", {})}
        text = self._get(did)
        # 撞上人机验证页：不编假地址，parse=1 交回播放器，让真人在播放器网页里点一次验证
        if self._is_cf(text) or not text:
            return {"parse": 1, "playUrl": "", "url": did, "header": getattr(self, "mheaders", {})}
        # 按 flag 找它对应的嵌套地址，parse=1 交回播放器，让播放器在嵌套页里嗅探 m3u8
        # （嵌套页里跑 JS 才会生成带 token 的 m3u8，爬虫直接抓页面是拿不到的）
        players = self._players(text)
        cont = _PLAYER_CONTAINER.get(str(flag).strip())
        if cont and cont in players:
            return {"parse": 1, "playUrl": "", "url": players[cont], "header": getattr(self, "mheaders", {})}
        # 兜底：页面里有任何 filmcdm / filmcdn / voe / playmogo / morencius 嵌套地址，先拿第一个
        for m in re.finditer(r'(https?://[^\s"\'<>]*(?:filmcdm\.top|filmcdn\.top|voe\.sx|playmogo\.com|morencius\.com)[^\s"\'<>]*)', text):
            u = self._fix(html.unescape(m.group(1)).strip())
            if self._is_ad(u) or self._is_cf(u) or self._is_bad_url(u): continue
            if u.endswith(".m3u8") or u.endswith(".mp4"):
                return {"parse": 0, "playUrl": "", "url": u, "header": getattr(self, "mheaders", {})}
            if u.startswith("http"): return {"parse": 1, "playUrl": "", "url": u, "header": getattr(self, "mheaders", {})}
        for pat in [r'(https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*)', r'<iframe[^>]+src=["\']([^"\']+)["\']', r'<video[^>]+src=["\']([^"\']+)["\']', r'file\s*:\s*["\']([^"\']+\.(?:m3u8|mp4)[^"\']*)["\']', r'source\s+src=["\']([^"\']+)["\']', r'(?:video_url|play_url|url)\s*[:=]\s*["\']([^"\']+\.(?:m3u8|mp4)[^"\']*)["\']']:
            for m in re.finditer(pat, text):
                u = self._fix(html.unescape(m.group(1)).strip())
                if self._is_ad(u) or self._is_cf(u) or self._is_bad_url(u): continue
                if u.startswith("http"): return {"parse": 0, "playUrl": "", "url": u, "header": getattr(self, "mheaders", {})}
        return {"parse": 1, "playUrl": "", "url": did, "header": getattr(self, "mheaders", {})}
