# coding=utf-8
# 柚子短剧 (yzdju3.lol) - 只做短剧, 不含魔改(ai-adult/remix)/换脸(ai-face-swap)
# 列表: /api/catalogue/browse?sort=&page=&navigation=1[&category=|&tag=] 返回卡片HTML+data-total
# 搜索: /api/catalogue/search?q=&kind=works&page= 混合结果, 只留 /dramas/ 卡片
# 详情: /dramas/<slug>/ 选集 /dramas/<slug>/season-N/episode-M/
# 播放: POST /api/account/bootstrap 游客账号 -> POST /api/playback/<videoId>?mode=series
#       返回 grant url(master.m3u8), 需带 session cookie(eden_play_*) 播放; 免费, 无VIP
# ext 可填 cf_clearance Cookie 字符串或 {"cookie": "..."} 应对 Cloudflare 验证
import re, html, json, math, time, requests, urllib.parse
from concurrent.futures import ThreadPoolExecutor
from base.spider import Spider

HOST = "https://yzdju3.lol"
PAGE_SIZE = 24
CATEGORIES = [
    ("sort:popular", "柚子热播"),
    ("sort:latest", "柚子上新"),
    ("sort:updated", "柚子连载"),
    ("category:urban", "都市"),
    ("category:campus", "校园"),
    ("category:costume", "古装"),
    ("category:cultivation", "修仙"),
    ("category:wealthy-family", "豪门"),
    ("category:family-ethics", "家庭伦理"),
    ("category:martial-arts", "武侠"),
    ("tag:yu-jie", "御姐"),
    ("tag:shu-nu", "熟女"),
    ("tag:mu-zi", "母子"),
    ("tag:hou-gong", "后宫"),
    ("tag:ren-qi", "人妻"),
    ("tag:tiao-jiao", "调教"),
    ("tag:chuan-yue", "穿越"),
    ("tag:xi-tong", "系统"),
    ("tag:ni-xi", "逆袭"),
    ("tag:fu-chou", "复仇"),
    ("tag:chong-sheng", "重生"),
    ("tag:qi-huan", "奇幻"),
    ("rank_episodes", "集数排名"),
]
AD_WORDS = ["广告", "棋牌", "赌场", "博彩", "澳门", "新葡京", "注册送", "直播间"]
BAD_HOSTS = (".invalid", ".example", ".test")


class Spider(Spider):
    def getName(self):
        return "柚子短剧"

    def init(self, extend=""):
        self.ua = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                   "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")
        self.session = requests.Session()
        self.headers = {"User-Agent": self.ua, "Referer": HOST + "/",
                        "Accept-Language": "zh-CN,zh;q=0.9"}
        self.cache = {}
        self._guest_ready = False
        self._rank_cache = None
        self._rank_time = 0
        cookie = ""
        if extend:
            try:
                ext = json.loads(extend)
                if isinstance(ext, dict):
                    cookie = ext.get("cookie") or ext.get("cf_clearance") or ""
                elif isinstance(ext, str):
                    cookie = ext
            except Exception:
                cookie = extend if isinstance(extend, str) else ""
            cookie = (cookie or "").strip()
            if cookie and "=" not in cookie:
                cookie = "cf_clearance=" + cookie
        if cookie:
            self.headers["Cookie"] = cookie

    # ---------- 基础 ----------
    def _get(self, url, timeout=20):
        if url in self.cache:
            return self.cache[url]
        text = ""
        for _ in range(3):
            try:
                r = self.session.get(url, headers=self.headers, timeout=timeout)
                r.encoding = "utf-8"
                if r.status_code == 200 and len(r.text) > 300:
                    text = r.text
                    break
            except Exception:
                pass
        if text:
            self.cache[url] = text
        return text

    def _txt(self, s):
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html.unescape(s or ""))).strip()

    def _fix(self, u):
        u = html.unescape((u or "").strip())
        if not u or any(b in u for b in BAD_HOSTS):
            return ""
        if u.startswith("//"):
            return "https:" + u
        if u.startswith("/"):
            return HOST + u
        return u

    def _ep_count(self, remarks):
        m = re.search(r"(\d+)\s*集", remarks or "")
        return int(m.group(1)) if m else 0

    def _cards(self, text):
        """解析 drama-card, 只留 /dramas/<slug>/ 短剧卡片"""
        out, seen = [], set()
        for block in re.findall(r'<article class="drama-card.*?</article>', text or "", re.S):
            m = re.search(r'href="(/dramas/([a-z0-9-]+)/)"', block)
            if not m:
                continue
            slug = m.group(2)
            if slug in ("category", "page") or slug in seen:
                continue
            tm = re.search(r'class="drama-card-title"[^>]*title="([^"]+)"', block) or \
                re.search(r'aria-label="查看详情：([^"]+)"', block)
            title = self._txt(tm.group(1)) if tm else ""
            if not title or any(w in title for w in AD_WORDS):
                continue
            pm = re.search(r'<img[^>]+src="([^"]+)"', block)
            pic = self._fix(pm.group(1)) if pm else ""
            em = re.search(r'home-card-episodes-long">([^<]+)<', block)
            remarks = self._txt(em.group(1)) if em else ""
            seen.add(slug)
            out.append({"vod_id": slug, "vod_name": title, "vod_pic": pic,
                        "vod_remarks": remarks})
        return out

    def _browse_url(self, tid, pg):
        params = {"page": str(pg), "navigation": "1", "sort": "updated"}
        if tid.startswith("sort:"):
            params["sort"] = tid[5:]
        elif tid.startswith("category:"):
            params["category"] = tid[9:]
        elif tid.startswith("tag:"):
            params["tag"] = tid[4:]
        return HOST + "/api/catalogue/browse?" + urllib.parse.urlencode(params)

    def _browse(self, tid, pg):
        text = self._get(self._browse_url(tid, pg))
        total_m = re.search(r'data-total="(\d+)"', text)
        total = int(total_m.group(1)) if total_m else 0
        videos = self._cards(text)
        pagecount = max(1, math.ceil(total / PAGE_SIZE)) if total else pg
        return {"list": videos, "page": pg, "pagecount": pagecount,
                "limit": PAGE_SIZE, "total": total or len(videos)}

    # ---------- 集数排名 ----------
    def _rank_list(self):
        now = time.time()
        if self._rank_cache and now - self._rank_time < 1800:
            return self._rank_cache
        first = self._browse("sort:updated", 1)
        pagecount = first["pagecount"]
        items = {v["vod_id"]: v for v in first["list"]}

        def fetch(pg):
            try:
                return self._cards(self._get(self._browse_url("sort:updated", pg)))
            except Exception:
                return []

        if pagecount > 1:
            with ThreadPoolExecutor(max_workers=8) as ex:
                for videos in ex.map(fetch, range(2, pagecount + 1)):
                    for v in videos:
                        old = items.get(v["vod_id"])
                        if not old or self._ep_count(v["vod_remarks"]) > self._ep_count(old["vod_remarks"]):
                            items[v["vod_id"]] = v
        ranked = sorted(items.values(),
                        key=lambda v: (-self._ep_count(v["vod_remarks"]), v["vod_name"]))
        if ranked:
            self._rank_cache = ranked
            self._rank_time = now
        return ranked or (self._rank_cache or [])

    # ---------- TVBox 接口 ----------
    def homeContent(self, filter):
        return {"class": [{"type_id": tid, "type_name": name} for tid, name in CATEGORIES],
                "filters": {}}

    def homeVideoContent(self):
        return {"list": self._browse("sort:popular", 1)["list"]}

    def categoryContent(self, tid, pg, filter, extend):
        pg = max(1, int(pg or 1))
        if tid == "rank_episodes":
            ranked = self._rank_list()
            per = 50
            pagecount = max(1, math.ceil(len(ranked) / per))
            chunk = ranked[(pg - 1) * per: pg * per]
            videos = []
            for i, v in enumerate(chunk):
                rank = (pg - 1) * per + i + 1
                videos.append({"vod_id": v["vod_id"], "vod_name": v["vod_name"],
                               "vod_pic": v["vod_pic"],
                               "vod_remarks": "第%d名 · %s" % (rank, v["vod_remarks"] or "集数未知")})
            return {"list": videos, "page": pg, "pagecount": pagecount,
                    "limit": per, "total": len(ranked)}
        return self._browse(tid, pg)

    def detailContent(self, ids):
        slug = str(ids[0]).strip().strip("/")
        if slug.startswith("dramas/"):
            slug = slug.split("/")[1]
        text = self._get("%s/dramas/%s/" % (HOST, slug))
        if not text:
            return {"list": []}
        tm = re.search(r'property="og:title" content="([^"]+)"', text)
        title = self._txt(tm.group(1)) if tm else slug
        title = re.sub(r"(AI成人短剧|成人短剧)?免费在线观看.*$", "", title).strip() or slug
        pm = re.search(r'property="og:image" content="([^"]+)"', text)
        pic = self._fix(pm.group(1)) if pm else ""
        dm = re.search(r'property="og:description" content="([^"]+)"', text)
        desc = self._txt(dm.group(1)) if dm else ""
        desc = re.sub(r"^AI短剧简介：", "", desc)
        desc = re.sub(r"\s*在柚子短剧免费观看全集.*$", "", desc).strip()
        tags = []
        for t in re.findall(r'href="/tags/[^"]+"[^>]*>(?:<span>)?([^<]{1,12})', text):
            t = self._txt(t)
            if t and t not in tags:
                tags.append(t)
        eps, seen = [], set()
        for m in re.finditer(r'href="(/dramas/%s/season-(\d+)/episode-(\d+)/)"([^>]*)>' % re.escape(slug), text):
            path, season, ep = m.group(1), int(m.group(2)), int(m.group(3))
            if path in seen:
                continue
            seen.add(path)
            name = "第%d集" % ep if season == 1 else "第%d季第%d集" % (season, ep)
            if 'data-paid="true"' in m.group(4):
                name += " · 付费"
            eps.append((season, ep, name, path))
        eps.sort()
        play_url = "#".join("%s$%s" % (name, path) for _, _, name, path in eps)
        remarks = ""
        if eps:
            remarks = "更新至%d集" % max(e[1] for e in eps if e[0] == max(x[0] for x in eps))
        vod = {"vod_id": slug, "vod_name": title, "vod_pic": pic,
               "vod_remarks": remarks, "vod_content": desc,
               "type_name": " / ".join(tags[:6]),
               "vod_play_from": "柚子短剧", "vod_play_url": play_url}
        return {"list": [vod]}

    def searchContent(self, key, quick, pg="1"):
        pg = max(1, int(pg or 1))
        url = HOST + "/api/catalogue/search?" + urllib.parse.urlencode(
            {"q": key, "kind": "works", "page": str(pg)})
        text = self._get(url)
        videos = self._cards(text)
        pm = re.search(r'data-pages="(\d+)"', text)
        pagecount = int(pm.group(1)) if pm else pg
        return {"list": videos, "page": pg, "pagecount": pagecount,
                "limit": PAGE_SIZE, "total": len(videos)}

    def _ensure_guest(self, referer):
        if self._guest_ready:
            return True
        try:
            r = self.session.post(HOST + "/api/account/bootstrap", json={},
                                  headers=dict(self.headers, Origin=HOST, Referer=referer),
                                  timeout=20)
            if r.status_code == 200:
                self._guest_ready = True
                return True
        except Exception:
            pass
        return False

    def playerContent(self, flag, id, vipFlags):
        path = id if id.startswith("/") else "/" + id
        ep_url = HOST + path
        header = {"User-Agent": self.ua, "Referer": ep_url}
        text = self._get(ep_url)
        vm = re.search(r'data-video="([^"]+)"', text)
        if vm:
            vid = vm.group(1)
            for attempt in range(2):
                if not self._ensure_guest(ep_url):
                    break
                try:
                    r = self.session.post(
                        "%s/api/playback/%s?mode=series&startup=1" % (HOST, vid),
                        json={}, headers=dict(self.headers, Origin=HOST, Referer=ep_url),
                        timeout=20)
                    if r.status_code == 401 and attempt == 0:
                        self._guest_ready = False
                        continue
                    if r.status_code == 200:
                        grant = r.json()
                        url = grant.get("url") or ""
                        if url and ".m3u8" in url and not any(b in url for b in BAD_HOSTS):
                            cookies = "; ".join(
                                "%s=%s" % (c.name, c.value) for c in self.session.cookies
                                if c.name.startswith("eden_"))
                            if cookies:
                                header["Cookie"] = cookies
                            return {"parse": 0, "playUrl": "",
                                    "url": urllib.parse.urljoin(HOST + "/", url),
                                    "header": header}
                    break
                except Exception:
                    break
        # 兜底: 网页嗅探
        return {"parse": 1, "playUrl": "", "url": ep_url, "header": header}

    def localProxy(self, param):
        return None

    def liveContent(self, url):
        return {"list": []}

    def manualVideoCheck(self):
        return False
