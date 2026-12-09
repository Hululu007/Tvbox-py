# -*- coding: utf-8 -*-
# TVBox Python 源：短剧one (duanju.one)
# 由 Hamo 插件 one.js v1.0.6（Rocky / 蝴蝶影视）转换，2026-12-09。
#
# 播放：免费集走 /player/public-media/{episodeId}/grant 拿签名 MP4 直链
#   (cdn.duanju.one/...mp4?verify=...，签名有效期 3600 秒)。
#   CDN 有防盗链：请求必须同时带浏览器 UA + Referer(duanju.one 域内)，
#   缺任一返回 403（2026-12-09 新加坡 IP 实测：裸请求/仅UA/仅Referer/
#   错误Referer 均 403；UA+Referer Range 请求 206，ftyp 魔数正常）。
#   因此 playerContent 返回 parse=0 + header{User-Agent, Referer}，
#   不需要 localProxy 中转，也不需要 one.js 里那种自备 Worker 代理。
# 付费集：选集名标「（需权益）」。有站方登录 Cookie 时走 CSRF +
#   /player/sessions/acquire 会话接口拿地址；Cookie 通过 ext 传入，
#   ext 可为纯 Cookie 字符串，或 JSON {"cookie": "...", "host": "..."}。
#   无 Cookie 时付费集返回剧集页 parse=1 嗅探兜底（大概率播不了，
#   需开通 VIP/积分购买整部并填 Cookie）。不硬编码任何账号。
# 注意：VM 出口 IP 被 duanju.one 的 Cloudflare 挑战挡（403 Just a moment），
#   新加坡 IP 与手机 IP 正常；requests 版插件无法自解人机验证。
# 健壮性（2026-12-09）：Wilson 手机列表全空，疑似出口 IP 被 CF 挑战/429
#   限流。_get 加退避重试（换 UA、429 尊重 Retry-After），列表结果会话内
#   缓存（新鲜期 10 分钟，抓取失败回上次成功列表），剧场分类失败时尝试
#   首页无参地址填充。播放逻辑未动。
# 第二轮（2026-12-09 晚）：列表又空。重试加到 5 次（退避 1/2/4/7 秒）、
#   完整浏览器头、首次请求先访问首页预热拿 cookie；ext 的 Cookie
#   （含 cf_clearance）列表/详情抓取也带上。仍空就是 IP 被 CF 挑战，
#   需换代理节点或在 ext 填 cf_clearance。

import re
import json
import html as _html
import random
import time
import urllib.parse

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
    DEFAULT_HOST = "https://duanju.one"
    UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
          "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
          "Mobile/15E148 Safari/604.1")
    # 重试时轮换 UA：移动 -> 桌面 -> 另一移动版本，避开单 UA 被 CF 盯上
    UA_POOL = [
        UA,
        ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
         "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
        ("Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) "
         "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 "
         "Mobile/15E148 Safari/604.1"),
        ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
         "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 "
         "Safari/605.1.15"),
        ("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
         "(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"),
    ]
    RETRY_DELAYS = [1, 2, 4, 7]  # 5 次尝试之间的退避秒数
    CACHE_TTL = 600        # 列表新鲜缓存 10 分钟，期内不重复请求（防限流）
    CACHE_STALE_TTL = 3600  # 抓取失败时可用上次成功列表兜底的时长
    TAGS = [
        ("Editor-Choice", "小编推荐"), ("girl-dom", "GB向"), ("ntr", "NTR"),
        ("sm-ai-dramer", "SM调教"), ("Xianxia", "仙侠"),
        ("Humiliation", "凌辱"), ("story", "剧情"), ("Historical", "古装"),
        ("lesbian", "女同"), ("Home", "家庭"), ("Fantasy", "幻想"),
        ("outdoor", "户外"), ("dark-content", "暗黑"), ("school", "校园"),
        ("Workplace", "职场"), ("exposure-exhibitionism", "露出"),
    ]
    CHARGE_FILTER = {
        "key": "charge", "name": "收费类型",
        "value": [{"n": "全部", "v": ""}, {"n": "免费", "v": "free"},
                  {"n": "VIP / 积分", "v": "vip"}, {"n": "已完结", "v": "completed"}],
    }
    PERIOD_FILTER = {
        "key": "period", "name": "周期",
        "value": [{"n": "今天", "v": "today"}, {"n": "昨天", "v": "yesterday"},
                  {"n": "近7天", "v": "week"}],
    }

    def __init__(self):
        super(Spider, self).__init__()
        self.host = self.DEFAULT_HOST
        self.cookie = ""
        self.session = requests.Session() if _HAS_REQUESTS else None
        self._list_cache = {}  # url -> (timestamp, items)
        self._warmed = False   # 首页预热只做一次

    def getName(self):
        return "短剧one"

    def init(self, extend=""):
        ext = extend or getattr(self, "ext", "") or ""
        if isinstance(ext, dict):
            self._apply_ext(ext)
        elif isinstance(ext, str) and ext.strip():
            s = ext.strip()
            if s.startswith("{"):
                try:
                    self._apply_ext(json.loads(s))
                except Exception:
                    self.cookie = s
            else:
                self.cookie = s
        return None

    def _apply_ext(self, cfg):
        host = str(cfg.get("host") or "").strip()
        if host:
            if not host.startswith(("http://", "https://")):
                host = "https://" + host
            self.host = host.rstrip("/")
        cookie = str(cfg.get("cookie") or cfg.get("cookies") or "").strip()
        cf = str(cfg.get("cf_clearance") or cfg.get("cfClearance")
                 or "").strip()
        if cf and "cf_clearance=" not in cookie:
            cf_pair = cf if cf.startswith("cf_clearance=") \
                else "cf_clearance=" + cf
            cookie = (cookie + "; " + cf_pair).strip("; ")
        if cookie:
            self.cookie = cookie

    # ---------- HTTP ----------
    def _headers(self, with_cookie=None, referer=None, ua=None):
        h = {"User-Agent": ua or self.UA,
             "Referer": referer or (self.host + "/"),
             "Accept": ("text/html,application/xhtml+xml,application/xml;"
                        "q=0.9,image/avif,image/webp,*/*;q=0.8"),
             "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
             "Upgrade-Insecure-Requests": "1",
             "Sec-Fetch-Dest": "document",
             "Sec-Fetch-Mode": "navigate",
             "Sec-Fetch-Site": "same-origin",
             "Sec-Fetch-User": "?1"}
        # with_cookie=None 时只要 ext 填了 Cookie 就带上（含 cf_clearance），
        # 列表/详情抓取也吃得到；显式 False 才不带
        if with_cookie is not False and self.cookie:
            h["Cookie"] = self.cookie
        return h

    def _warmup(self):
        """首次请求前先访问首页预热，拿站方 cookie 进 session，会话内一次。"""
        if self._warmed or not self.session:
            return
        self._warmed = True
        try:
            self.session.get(self.host + "/",
                             headers=self._headers(ua=self.UA),
                             timeout=12,
                             proxies=self.session.proxies or None)
        except Exception:
            pass

    def _get(self, url, with_cookie=None):
        """Return (status, text); (0, '') on network error / CF challenge.

        失败退避重试共 5 次（间隔 1/2/4/7 秒）：网络异常、CF challenge、
        429、5xx 可重试，重试轮换 UA；429 尊重 Retry-After（上限 10 秒）。
        404/410 等确定性状态不重试。首次非首页请求先预热首页拿 cookie。
        走 requests.Session，吃 Yingxia 壳的系统代理与 Cloudflare 中继
        （urllib 会绕过，见 SupJav 教训）。
        """
        if not self.session:
            return 0, ""
        if url.rstrip("/") != self.host:
            self._warmup()
        for attempt in range(5):
            ua = self.UA_POOL[attempt % len(self.UA_POOL)]
            wait = self.RETRY_DELAYS[attempt] \
                if attempt < len(self.RETRY_DELAYS) else 7
            try:
                r = self.session.get(
                    url, headers=self._headers(with_cookie, ua=ua),
                    timeout=15 if attempt == 0 else 12,
                    proxies=self.session.proxies or None)
                text = r.text or ""
                status = r.status_code
                if self._is_challenge(text, status):
                    status, text = 0, ""
                elif status == 429:
                    try:
                        wait = min(10.0, max(wait, float(
                            r.headers.get("Retry-After") or wait)))
                    except Exception:
                        pass
                    status, text = 0, ""
                elif status >= 500:
                    status, text = 0, ""
                if text or status:
                    # 成功或确定性状态（如 404）直接返回
                    return status, text
            except Exception:
                pass
            if attempt < 4:
                time.sleep(wait)
        return 0, ""

    # ---------- 列表缓存 ----------
    def _cache_get(self, key, fresh_only=False):
        hit = self._list_cache.get(key)
        if not hit:
            return None
        ts, items = hit
        age = time.time() - ts
        if age <= self.CACHE_TTL or (not fresh_only
                                     and age <= self.CACHE_STALE_TTL):
            return [dict(x) for x in items]
        return None

    def _cache_put(self, key, items):
        if items:
            self._list_cache[key] = (time.time(), [dict(x) for x in items])

    @staticmethod
    def _is_challenge(text, status):
        if re.search(r"<title>[^<]*(Just a moment|Attention Required)", text or ""):
            return True
        low = (text or "").lower()
        return (status in (403, 503)
                and ("challenge-platform" in low or "cloudflare" in low
                     or "cf-chl" in low)
                and "drama-card" not in text
                and "data-series-player" not in text)

    # ---------- 文本/卡片解析（移植 one.js） ----------
    @staticmethod
    def _clean(s):
        s = re.sub(r"<[^>]*>", " ", s or "")
        return re.sub(r"\s+", " ", _html.unescape(s)).strip()

    def _poster(self, raw):
        u = (raw or "").strip()
        if not u or u.startswith("data:"):
            return ""
        if not u.startswith(("http://", "https://")):
            u = self.host + (u if u.startswith("/") else "/" + u)
        if any(x in u.lower() for x in (".invalid", ".example", ".test",
                                        "placeholder", "loading")):
            return ""
        return u + "@Referer=" + urllib.parse.quote(self.host + "/", safe="")

    def _card(self, slug, title, cover, count, badge, tags):
        remark = ""
        if count:
            remark = "%s集" % count
        if badge and badge != "免费":
            remark = (remark + " · " + badge) if remark else badge
        return {"vod_id": slug, "vod_name": title,
                "vod_pic": self._poster(cover), "vod_remarks": remark,
                "vod_tag": ",".join(tags) if tags else ""}

    @staticmethod
    def _card_tags(inner):
        m = re.search(r'<div class="card-tags">([\s\S]*?)</div>', inner)
        if not m:
            return []
        return [Spider._clean(x) for x in re.findall(r"<span>([^<]+)</span>", m.group(1))
                if Spider._clean(x)]

    def _parse_cards(self, page_html):
        items, seen = [], set()
        for slug, inner in re.findall(
                r'<a class="drama-card" href="[^"]*/drama/([^"/]+)">([\s\S]*?)</a>',
                page_html):
            if slug in seen:
                continue
            tm = re.search(r"<h2>([^<]*)</h2>", inner)
            title = self._clean(tm.group(1)) if tm else ""
            if not title:
                continue
            seen.add(slug)
            im = re.search(r'<img src="([^"]+)"', inner)
            bm = re.search(r'<span class="badge (?:free|paid)">([^<]*)</span>', inner)
            cm = re.search(r'<span class="episode-count">(\d+)\s*集</span>', inner)
            items.append(self._card(slug, title, im.group(1) if im else "",
                                    cm.group(1) if cm else "",
                                    self._clean(bm.group(1)) if bm else "",
                                    self._card_tags(inner)))
        if items:
            return items
        return (self._parse_update_cards(page_html, seen)
                or self._parse_ranking_cards(page_html, seen)
                or self._parse_cards_fallback(page_html, seen))

    def _parse_update_cards(self, page_html, seen):
        items = []
        for inner in re.findall(r'<article class="update-card">([\s\S]*?)</article>',
                                page_html):
            sm = re.search(r'class="update-detail" href="[^"]*/drama/([^"/]+)"', inner)
            tm = re.search(r"<h3><a[^>]*>([^<]*)</a></h3>", inner)
            if not sm or not tm or sm.group(1) in seen:
                continue
            title = self._clean(tm.group(1))
            if not title:
                continue
            seen.add(sm.group(1))
            im = re.search(r'<img src="([^"]+)"', inner)
            bm = re.search(r'<span class="update-access-badge">([^<]*)</span>', inner)
            cm = re.search(r"共\s*(\d+)\s*集", inner)
            tg = re.search(r'<div class="update-tags">([\s\S]*?)</div>', inner)
            tags = [self._clean(x) for x in
                    re.findall(r"<a[^>]*>([^<]+)</a>", tg.group(1))] if tg else []
            item = self._card(sm.group(1), title, im.group(1) if im else "",
                              cm.group(1) if cm else "",
                              self._clean(bm.group(1)) if bm else "", tags)
            rm = re.search(r'<p class="update-range">([\s\S]*?)</p>', inner)
            if rm and self._clean(rm.group(1)):
                item["vod_remarks"] = (item["vod_remarks"] + " · "
                                       + self._clean(rm.group(1))).strip(" ·")
            items.append(item)
        return items

    def _parse_ranking_cards(self, page_html, seen):
        items = []
        for slug, inner in re.findall(
                r'<a class="ranking-link" href="[^"]*/drama/([^"/]+)">([\s\S]*?)</a>',
                page_html):
            if slug in seen:
                continue
            tm = re.search(r"<h3>([^<]*)</h3>", inner)
            title = self._clean(tm.group(1)) if tm else ""
            if not title:
                continue
            seen.add(slug)
            im = re.search(r'<img src="([^"]+)"', inner)
            cm = re.search(r"(\d+)\s*个分集", inner)
            badge = ""
            for sp in re.findall(r"<span[^>]*>([^<]*)</span>", inner):
                if self._clean(sp) in ("免费", "部分付费", "付费"):
                    badge = self._clean(sp)
            item = self._card(slug, title, im.group(1) if im else "",
                              cm.group(1) if cm else "", badge, [])
            pm = re.search(r"<b>([\d,]+)</b><span>次播放</span>", inner)
            if pm:
                item["vod_remarks"] = (item["vod_remarks"] + " · "
                                       + pm.group(1) + "次播放").strip(" ·")
            items.append(item)
        return items

    def _parse_cards_fallback(self, page_html, seen):
        items = []
        for m in re.finditer(r'<a[^>]+href="[^"]*/drama/([^"/]+)"[^>]*>([\s\S]*?)</a>',
                             page_html):
            slug, inner = m.group(1), m.group(2)
            tag = m.group(0)[:m.group(0).index(">") + 1]
            if slug in seen or "/ep/" in tag or "/special/" in tag:
                continue
            tm = (re.search(r'title="([^"]*)"', tag)
                  or re.search(r"<h2[^>]*>([^<]*)</h2>", inner))
            title = self._clean(tm.group(1)) if tm else ""
            if not title:
                t = self._clean(inner)
                for mark in ("免费", "部分付费", "付费", "需权益"):
                    at = t.find(mark)
                    if at > 0:
                        t = t[:at]
                title = t[:40].strip()
            if not title:
                continue
            seen.add(slug)
            im = re.search(r'<img[^>]+src="([^"]+)"', inner)
            items.append(self._card(slug, title, im.group(1) if im else "",
                                    "", "", []))
        return items

    # ---------- 分类/列表/搜索 ----------
    def _classes(self):
        classes = [{"type_id": "all", "type_name": "剧场"},
                   {"type_id": "updates", "type_name": "上新"},
                   {"type_id": "rankings", "type_name": "排行版"}]
        for slug, name in self.TAGS:
            classes.append({"type_id": "tag-" + slug, "type_name": name})
        return classes

    def _filters(self):
        filters = {"all": [self.CHARGE_FILTER],
                   "updates": [self.PERIOD_FILTER]}
        for slug, _name in self.TAGS:
            filters["tag-" + slug] = [self.CHARGE_FILTER]
        return filters

    def _list_url(self, url):
        fresh = self._cache_get(url, fresh_only=True)
        if fresh is not None:
            return fresh
        status, text = self._get(url)
        items = self._parse_cards(text) if text and status < 400 else []
        if items:
            self._cache_put(url, items)
            return items
        # 抓取失败/被限流：回上次成功列表，而不是空
        return self._cache_get(url) or []

    def homeContent(self, filter=False):
        return {"class": self._classes(), "filters": self._filters(),
                "list": self._list_url(self.host + "/")}

    def homeVideoContent(self):
        return {"list": self._list_url(self.host + "/")}

    def categoryContent(self, tid, pg, filter=False, extend=None):
        try:
            pg = max(1, int(pg))
        except Exception:
            pg = 1
        ext = extend if isinstance(extend, dict) else {}
        tid = str(tid or "all")
        charge = str(ext.get("charge") or "").strip()
        if tid == "updates":
            period = str(ext.get("period") or "today").strip()
            url = self.host + "/updates"
            params = []
            if period and period != "today":
                params.append("period=" + urllib.parse.quote(period))
        elif tid == "rankings":
            url = self.host + "/rankings"
            params = []
        elif tid.startswith("tag-"):
            url = self.host + "/tag/" + urllib.parse.quote(tid[4:])
            params = []
        else:
            tid = "all"
            url = self.host + "/"
            params = []
        # 只带有效参数：第 1 页不带 page、收费“全部”不带空 filter，
        # 避免站方对无参/空参返回空列表（剧场第 1 页即首页本身）
        if pg > 1:
            params.append("page=%d" % pg)
        if charge and (tid == "all" or tid.startswith("tag-")):
            params.append("filter=" + urllib.parse.quote(charge))
        if params:
            url += "?" + "&".join(params)
        fresh = self._cache_get(url, fresh_only=True)
        if fresh is not None:
            items = fresh
        else:
            status, text = self._get(url)
            items = self._parse_cards(text) if text and status < 400 else []
            if pg > 1 and tid in ("updates", "rankings") and items \
                    and "page=" not in text:
                items = []
            if items:
                self._cache_put(url, items)
            else:
                # 失败回上次成功列表；剧场第 1 页再尝试首页填充
                items = self._cache_get(url) or []
                if not items and tid == "all" and pg == 1 and not charge:
                    items = self._list_url(self.host + "/")
        return {"list": items, "page": pg,
                "pagecount": pg + 1 if items else pg,
                "limit": len(items), "total": 0}

    def searchContent(self, key, quick=False, pg="1"):
        try:
            pg = max(1, int(pg))
        except Exception:
            pg = 1
        kw = re.sub(r"\s+", " ", str(key or "")).strip()
        if not kw:
            return {"list": [], "page": pg, "pagecount": pg, "limit": 0,
                    "total": 0}
        items = self._list_url("%s/?q=%s&page=%d"
                               % (self.host, urllib.parse.quote(kw), pg))
        return {"list": items, "page": pg,
                "pagecount": pg + 1 if items else pg,
                "limit": len(items), "total": 0}

    # ---------- 详情 ----------
    @staticmethod
    def _parse_episodes(page_html):
        eps, seen = [], set()

        def push(kind, key, paid):
            if (kind, key) in seen:
                return
            seen.add((kind, key))
            name = ("特辑" + key.replace("sp-", "")) if kind == "special" \
                else ("第%s集" % key)
            if paid:
                name += "（需权益）"
            eps.append({"kind": kind, "key": key, "paid": paid, "name": name})

        for paid_flag, kind, key in re.findall(
                r'<a class="[^"]*episode-(free|paid)" href="[^"]*/(ep|special)/([A-Za-z0-9-]+)"',
                page_html):
            push(kind, key, paid_flag == "paid")
        for key, inner in re.findall(
                r'<a[^>]+href="[^"]*/special/([A-Za-z0-9-]+)"[^>]*>([\s\S]*?)</a>',
                page_html):
            push("special", key, "需权益" in Spider._clean(inner))
        eps.sort(key=lambda e: (0 if e["kind"] == "ep" else 1,
                                int(re.sub(r"\D", "", e["key"]) or 0)))
        return eps

    @staticmethod
    def _parse_related(page_html):
        return [{"slug": s, "title": Spider._clean(t), "cover": c}
                for s, t, c in re.findall(
                    r'<a class="related-drama" href="/drama/([^"]+)" '
                    r'title="([^"]*)"[^>]*>[\s\S]*?'
                    r'<img class="related-drama-cover" src="([^"]+)"',
                    page_html)]

    @staticmethod
    def _parse_intro(page_html):
        m = re.search(r'drama-description-content">([\s\S]*?)</div>', page_html)
        if m:
            lines = [Spider._clean(p) for p in m.group(1).split("</p>")]
            intro = "\n".join(x for x in lines if x)
            if intro:
                return intro
        og = re.search(r'property="og:description" content="([^"]*)"', page_html)
        if og:
            return re.sub(r"^《[^》]*》第\s*\d+\s*集。", "",
                          Spider._clean(og.group(1)))
        return ""

    @staticmethod
    def _parse_tags(page_html):
        m = re.search(r'series-tags">([\s\S]*?)</div>', page_html)
        if not m:
            return []
        return [Spider._clean(x) for x in
                re.findall(r"<a[^>]*>([^<]+)</a>", m.group(1))
                if Spider._clean(x)]

    def detailContent(self, ids):
        slug = str(ids[0]) if ids else ""
        if not slug:
            return {"list": []}
        status, text = self._get("%s/drama/%s"
                                 % (self.host, urllib.parse.quote(slug)))
        if status >= 400 or not text:
            return {"list": []}
        tm = re.search(r"<h1[^>]*>([\s\S]*?)</h1>", text)
        title = self._clean(tm.group(1)) if tm else ""
        eps = self._parse_episodes(text)
        if not title or not eps:
            return {"list": []}
        pm = (re.search(r'property="og:image" content="([^"]+)"', text)
              or re.search(r'poster="([^"]+)"', text))
        paid = sum(1 for e in eps if e["paid"])
        play_from = ["短剧one"]
        play_url = ["#".join("%s$%s|%s|%s" % (e["name"], slug, e["kind"],
                                              e["key"]) for e in eps)]
        related = self._parse_related(text)
        if related:
            play_from.append("相关推荐")
            play_url.append("#".join("%s$rel|%s" % (
                r["title"].replace("$", "").replace("#", ""), r["slug"])
                for r in related))
        return {"list": [{
            "vod_id": slug,
            "vod_name": title,
            "vod_pic": self._poster(pm.group(1) if pm else ""),
            "vod_remarks": "共%d集 · %s" % (len(eps),
                                            "部分付费" if paid else "全部免费"),
            "vod_content": self._parse_intro(text),
            "vod_tag": ",".join(self._parse_tags(text)),
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }]}

    # ---------- 播放 ----------
    @staticmethod
    def _episode_id(page_html):
        for pat in (r'data-public-media-url="[^"]*/player/public-media/(\d+)"',
                    r'data-playback-episode="(\d+)"',
                    r'"episodeId":(\d+)'):
            m = re.search(pat, page_html or "")
            if m:
                return m.group(1)
        return ""

    def _grant_src(self, ep_id):
        """Return (kind, url): kind in src/paid/gone/error."""
        status, text = self._get("%s/player/public-media/%s/grant"
                                 % (self.host, ep_id))
        if status in (404, 410):
            return "gone", ""
        if status >= 400 or not text:
            return "error", ""
        try:
            data = json.loads(text)
        except Exception:
            return "error", ""
        src = data.get("src") if isinstance(data, dict) else ""
        if isinstance(src, str) and src.startswith("http"):
            return "src", src
        return "paid", ""

    def _session_src(self, ep_id, ep_url, page_html):
        """付费集：用用户自己的 Cookie 走 CSRF + acquire 会话。失败返回 ''。"""
        if not self.cookie or not self.session:
            return ""
        m = re.search(r'name="csrf-token" content="([^"]+)"', page_html or "")
        csrf = m.group(1) if m else ""
        if not csrf:
            status, text = self._get("%s/player/context/%s"
                                     % (self.host, ep_id), with_cookie=True)
            if status >= 400 or not text:
                return ""
            try:
                csrf = json.loads(text).get("csrf") or ""
            except Exception:
                csrf = ""
        if not csrf:
            return ""
        inst = "hamo-" + "".join(random.choice("0123456789abcdef")
                                 for _ in range(24))
        try:
            r = self.session.post(
                self.host + "/player/sessions/acquire",
                json={"episode": int(ep_id), "player": inst,
                      "instance": inst, "sequence": 1, "attempt": 1,
                      "replace": False},
                headers={"User-Agent": self.UA, "Referer": ep_url,
                         "Content-Type": "application/json",
                         "X-CSRF-TOKEN": csrf,
                         "X-Requested-With": "XMLHttpRequest",
                         "Cookie": self.cookie},
                timeout=20, proxies=self.session.proxies or None)
            if r.status_code >= 400:
                return ""
            src = json.loads(r.text).get("src") or ""
        except Exception:
            return ""
        if src.startswith("/"):
            src = self.host + src
        return src if src.startswith("http") else ""

    def _bootstrap_episode_id(self, slug, ep_key, kind):
        status, text = self._get("%s/drama/%s"
                                 % (self.host, urllib.parse.quote(slug)),
                                 with_cookie=True)
        if status >= 400 or not text:
            return ""
        base_id = self._episode_id(text)
        if not base_id:
            return ""
        for page in range(1, 5):
            status, frag = self._get(
                "%s/player/drama/%s/list/%s?page=%d"
                % (self.host, urllib.parse.quote(slug), base_id, page),
                with_cookie=True)
            if status >= 400 or not frag:
                return ""
            for m in re.finditer(r'<a[^>]+href="[^"]*/(ep|special)/([A-Za-z0-9-]+)"[^>]*>',
                                 frag):
                if m.group(1) == kind and m.group(2) == ep_key:
                    dm = (re.search(r'data-[a-z-]*id="(\d+)"', m.group(0))
                          or re.search(r"public-media/(\d+)", m.group(0)))
                    if dm:
                        return dm.group(1)
            if "?page=%d" % (page + 1) not in frag:
                break
        return ""

    def _resolve_episode(self, slug, kind, key):
        ep_url = "%s/drama/%s/%s/%s" % (self.host, urllib.parse.quote(slug),
                                        kind, urllib.parse.quote(key))
        status, text = self._get(ep_url, with_cookie=bool(self.cookie))
        if status >= 400 or not text:
            return "", ep_url
        ep_id = self._episode_id(text)
        if ep_id:
            kind_src, src = self._grant_src(ep_id)
            if kind_src == "src":
                return src, ep_url
            if kind_src == "gone":
                return "", ep_url
        if not self.cookie:
            return "", ep_url
        if not ep_id:
            ep_id = self._bootstrap_episode_id(slug, key, kind)
        if not ep_id:
            return "", ep_url
        return self._session_src(ep_id, ep_url, text), ep_url

    def playerContent(self, flag, id, vipFlags=None):
        raw = str(id or "").rsplit("$", 1)[-1].strip()
        parts = raw.split("|")
        src, ep_url = "", self.host + "/"
        if len(parts) == 2 and parts[0] == "rel":
            slug = parts[1]
            status, text = self._get("%s/drama/%s"
                                     % (self.host, urllib.parse.quote(slug)))
            eps = self._parse_episodes(text) if text else []
            if eps:
                src, ep_url = self._resolve_episode(slug, eps[0]["kind"],
                                                    eps[0]["key"])
        elif len(parts) == 3:
            src, ep_url = self._resolve_episode(parts[0], parts[1], parts[2])
        if src and ".invalid" not in src and ".example" not in src:
            # CDN 防盗链：必须带浏览器 UA + 站内 Referer，否则 403
            return {"parse": 0, "playUrl": "", "url": src,
                    "header": {"User-Agent": self.UA, "Referer": ep_url}}
        # 付费集无 Cookie / 解析失败：回剧集页嗅探兜底
        return {"parse": 1, "playUrl": "", "url": ep_url,
                "header": {"User-Agent": self.UA,
                           "Referer": self.host + "/"}}

    def isVideoFormat(self, url):
        return bool(re.search(r"\.(m3u8|mp4)(?:$|[?#])", str(url or ""), re.I))

    def manualVideoCheck(self):
        return False

    def localProxy(self, params):
        return [200, "text/plain", b""]

    def destroy(self):
        pass
