#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
丧尸片网（sangshipian.com）TVBox / CatVod Python 爬虫 —— 修复版

主要修复点：
1. 【没数据】原代码直连 http://www.sangshipian.com，很多网络下该域名被 DNS 污染 /
   屏蔽（返回 0.0.0.0）或 SNI 被重置，导致首页、分类全部为空。
   现在自动多线路访问：优先用未封的 apex 域名做 TLS 连接 + Host: www.sangshipian.com，
   失败再走普通 www、DoH 解析真实 IP、http 等备用线路，并带 HTML 缓存与重试。
2. 【不能播放】原代码只认一种 .m3u8 写法，且固定返回第一条线路；很多线路的 CDN
   已经失效，点进去就黑屏。现在：
   - 多种播放地址提取（var url / JSON / iframe / 通用 .m3u8）；
   - 播放前快速探测直链，失效自动切换到同集其它线路，并把可用的线路排到前面；
   - 返回的 header 带 Referer，兼容防盗链。
3. 【筛选不完善】原代码 filters 为空。现按站点真实筛选参数补齐：
   类型(13) / 地区(13) / 年代(动态年份+年代段) / 排序(时间·人气·评分)，
   全部走站点真实筛选 URL，可任意组合。（站点本身不支持筛选结果翻页，见第 7 条。）
4. 详情页解析修正：分类、地区、年份、备注、评分、完整简介、多线路多剧集，
   线路名用站点真实名称（危机云 / 生化云 ...），不再叫“线路0”。
5. 列表页解析加固：海报懒加载、备注、评分、分类前缀自动识别，分页数以站点页码为准。
6. vod_id 带上分类前缀（如 1_695），详情页少发 2 次无谓请求；兼容旧的无前缀 id。
7. 【不能翻页】原代码把无筛选的分类页拼成 9 段字段
   （/sangshidianying/1--------page2.html），站点不认这种页码，永远返回第 1 页，
   所以翻多少页内容都一样。实测站点只对“紧凑”地址
   /sangshidianying/1-page2.html 真正翻页，已改为无筛选时走紧凑地址。
   另：带筛选的分类地址和搜索地址站点会忽略 pageN（导航栏显示 0/N 或 1/N，
   每页都是第一页），所以筛选/搜索只取第 1 页并如实上报 1 页，
   不再显示永远重复的“下一页”。
"""

import re
import json
import time
import socket
import logging
import datetime
import warnings
import urllib.parse
from urllib.parse import urlsplit, urlunsplit
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from bs4 import BeautifulSoup

warnings.filterwarnings("ignore")

try:
    from base.spider import Spider as BaseSpider
except ImportError:  # 本地调试时没有 base.spider
    BaseSpider = object

logger = logging.getLogger(__name__)

try:  # 只屏蔽证书告警，不影响宿主日志配置
    requests.packages.urllib3.disable_warnings()
except Exception:
    pass


class Spider(BaseSpider):

    # ---------------------------------------------------------------- 站点常量
    BASE_URL = "https://www.sangshipian.com"   # 对外展示 / 播放地址统一用这个
    SITE_HOST = "www.sangshipian.com"          # HTTP Host 头
    SNI_HOST = "sangshipian.com"               # TLS 连接用（www 常被 SNI 封锁）
    USER_AGENT = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    )
    BASE_HEADERS = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Referer": "http://www.sangshipian.com/",
    }
    # 播放线路优先级（site 的“危机云”是主线路，通常最稳）
    LINE_PRIORITY = ["危机云", "末日云", "茅山云", "法师云", "猎人云", "生化云", "病毒云"]

    # 站点只有三个固定频道
    CATEGORY_MAP = {
        "1": {"name": "丧尸电影", "prefix": "/sangshidianying/"},
        "2": {"name": "丧尸电视剧", "prefix": "/sangshidianshiju/"},
        "3": {"name": "丧尸动漫", "prefix": "/sangshidongman/"},
    }
    CAT_PATH = {"sangshidianying": "1", "sangshidianshiju": "2", "sangshidongman": "3"}

    # DoH（直连 IP，避免被污染的本地 DNS 影响）
    DOH_ENDPOINTS = [
        "https://223.5.5.5/resolve?name={host}&type=A",
        "https://1.12.12.12/resolve?name={host}&type=A",
        "https://doh.pub/dns-query?name={host}&type=A",
        "https://dns.google/resolve?name={host}&type=A",
    ]
    STATIC_IPS = ["104.21.29.161", "172.67.149.115"]  # Cloudflare 最近一次解析结果

    # ---------------------------------------------------------------- 过滤项
    # 类型 => 站点筛选参数（/sangshidianying/1-<class>-------page1.html）
    CLASS_OPTIONS = [
        ("喜剧", "1"), ("爱情", "2"), ("动作", "3"), ("科幻", "4"),
        ("恐怖", "5"), ("战争", "6"), ("惊悚", "7"), ("犯罪", "8"),
        ("悬疑", "9"), ("奇幻", "10"), ("冒险", "11"), ("古装", "12"),
        ("鬼怪", "13"),
    ]
    # 地区 => 拼音参数（/sangshidianying/1------<area>--page1.html）
    AREA_OPTIONS = [
        ("大陆", "dalu"), ("美国", "meiguo"), ("香港", "xianggang"),
        ("台湾", "taiwan"), ("韩国", "hanguo"), ("日本", "riben"),
        ("泰国", "taiguo"), ("新加坡", "xinjiapo"), ("马来西亚", "malaixiya"),
        ("印度", "yindu"), ("英国", "yingguo"), ("法国", "faguo"),
        ("加拿大", "jianada"),
    ]
    # 年代段 => “起始,结束”参数
    YEAR_EXTRA = [
        ("1999-2009", "1999,2009"),
        ("90年代", "1990,1999"),
        ("80年代", "1980,1989"),
        ("更早", "1900,1980"),
    ]
    ORDER_OPTIONS = [
        ("按时间", "addtime"),
        ("按人气", "hits"),
        ("按评分", "gold"),
    ]
    # 筛选值在站点 URL 里的字段位置（0 是分类 id，8 是 pageN.html）
    # /{prefix}{id}-{class}-{lang}-{year}-{letter}-{order}-{area}-page{N}.html
    FILTER_INDEX = {
        1: ("class", "类型"),
        3: ("year", "年代"),
        5: ("order", "排序"),
        6: ("area", "地区"),
    }

    def __init__(self):
        try:
            super().__init__()
        except Exception:
            pass
        self.session = requests.Session()
        self.session.verify = False
        self.session.headers.update(self.BASE_HEADERS)
        adapter = HTTPAdapter(
            pool_connections=20, pool_maxsize=20,
            max_retries=Retry(total=1, backoff_factor=0.2,
                              status_forcelist=(429, 500, 502, 503, 504)),
        )
        self.session.mount("http://", adapter)
        self.session.mount("https://", adapter)
        self._page_cache = {}      # url -> (ts, text)
        self._cache_ttl = 120
        self._route = None         # 已探明的可用线路索引
        self._ip_map = {}          # host -> ip
        self._dns_patched = False
        self._good_lines = {}      # 线路名 -> 成功次数（用于排序）
        self._dead_hosts = {}      # 失效视频域名 -> 发现时间（短时间内不再探测）
        self._play_cache = {}      # 播放页 -> (ts, payload) 解析结果缓存

    # ================================================================ 基础接口
    def init(self, extend=""):
        """TVBox 传入的扩展配置（可选）：{"base": "...", "host": "..."} 便于自行换域名。"""
        ext = self._parse_ext(extend)
        if ext:
            base = str(ext.get("base") or "").rstrip("/")
            if base.startswith("http"):
                self.BASE_URL = base
                p = urlsplit(base)
                if p.hostname:
                    self.SITE_HOST = p.hostname
                    self.SNI_HOST = self._apex_of(p.hostname)
            host = str(ext.get("host") or "").strip()
            if host:
                self.SITE_HOST = host
                self.SNI_HOST = self._apex_of(host)

    @staticmethod
    def _apex_of(host):
        """www.x.com -> x.com（连接用 apex 域名，Host 头仍带 www）。"""
        host = (host or "").strip().lower()
        if host.startswith("www."):
            return host[4:]
        return host

    def getName(self):
        return "丧尸片网"

    def isVideoFormat(self, url):
        return bool(re.search(r"\.(m3u8|mp4|flv)(\?|$)", url or "", re.I))

    # ================================================================ 网络层
    def _parse_ext(self, ext):
        if not ext:
            return {}
        if isinstance(ext, dict):
            return ext
        if isinstance(ext, (bytes, bytearray)):
            ext = ext.decode("utf-8", "ignore")
        if isinstance(ext, str):
            for loader in (json.loads, lambda s: json.loads(s.replace("'", '"'))):
                try:
                    data = loader(ext)
                    if isinstance(data, dict):
                        return data
                except Exception:
                    continue
        return {}

    def _canonical(self, url):
        """把站内地址统一成 https://www.sangshipian.com/...，图片域名保持原样。"""
        if not url:
            return ""
        url = str(url).strip()
        if url.startswith("//"):
            url = "https:" + url
        if url.startswith("/"):
            return self.BASE_URL + url
        if not url.startswith("http"):
            return self.BASE_URL + "/" + url.lstrip("./")
        p = urlsplit(url)
        if p.hostname in ("www.sangshipian.com", "sangshipian.com"):
            return urlunsplit(("https", "www.sangshipian.com", p.path, p.query, ""))
        return url

    def _doh_resolve(self, host):
        """用 DoH 取真实 IP（本地 DNS 被污染时用）。"""
        for tpl in self.DOH_ENDPOINTS:
            try:
                r = self.session.get(tpl.format(host=host), timeout=6, verify=False,
                                     headers={"Accept": "application/dns-json"})
                if r.status_code != 200:
                    continue
                data = r.json()
                ips = [a.get("data") for a in data.get("Answer", [])
                       if a.get("type") == 1 and re.match(r"^\d+\.\d+\.\d+\.\d+$", a.get("data") or "")]
                if ips:
                    return ips
            except Exception:
                continue
        return list(self.STATIC_IPS)

    def _install_dns_patch(self, hosts):
        """在本地 DNS 失效时，把站点的解析临时指到 DoH 拿到的真实 IP。"""
        if self._dns_patched:
            return True
        ips = self._doh_resolve(hosts[0] if hosts else self.SNI_HOST)
        if not ips:
            return False
        for h in hosts:
            self._ip_map[h] = ips[0]
        self._ip_map["www.sangshipian.com"] = ips[0]
        self._ip_map["sangshipian.com"] = ips[0]
        orig_gai = socket.getaddrinfo
        ip_map = self._ip_map

        def gai(host, port, *args, **kwargs):
            ip = ip_map.get(host.lower()) if isinstance(host, str) else None
            if ip:
                return orig_gai(ip, port, *args, **kwargs)
            return orig_gai(host, port, *args, **kwargs)

        socket.getaddrinfo = gai
        self._dns_patched = True
        return True

    def _site_routes(self, path_qs):
        """返回按优先级排列的站内请求线路：(url, 额外 headers)。"""
        routes = []
        routes.append((f"https://{self.SNI_HOST}{path_qs}",
                       {"Host": self.SITE_HOST}))                      # 1. apex SNI + www Host（最通用）
        routes.append((f"https://{self.SITE_HOST}{path_qs}", {}))      # 2. 直连 www
        ip = self._ip_map.get(self.SNI_HOST)
        if ip:
            routes.append((f"https://{ip}{path_qs}",
                           {"Host": self.SITE_HOST}))                  # 3. IP + Host
        routes.append((f"http://{self.SNI_HOST}{path_qs}",
                       {"Host": self.SITE_HOST}))                      # 4. http 兜底
        if self._route is not None and 0 <= self._route < len(routes):
            routes.insert(0, routes.pop(self._route))
        return routes

    def _site_get(self, url, timeout=15):
        """抓站内页面，自动尝试多条访问线路。返回 HTML 文本或空串。"""
        p = urlsplit(url)
        if (p.hostname or "").lower() not in (self.SITE_HOST.lower(), self.SNI_HOST.lower()):
            resp = self._external_get(url, timeout=timeout)
            return resp.text if (resp is not None and resp.status_code == 200) else ""
        path_qs = p.path or "/"
        if p.query:
            path_qs += "?" + p.query
        last_err = None
        for attempt in range(2):
            for idx, (req_url, extra) in enumerate(self._site_routes(path_qs)):
                headers = dict(extra)
                if req_url.startswith("http://") and "Referer" not in headers:
                    headers.setdefault("Referer", self.BASE_URL + "/")
                try:
                    resp = self.session.get(req_url, headers=headers, timeout=timeout,
                                            allow_redirects=True, verify=False)
                    resp.encoding = "utf-8"   # 站点是 UTF-8，先定编码再做内容校验
                    text = resp.text or ""
                    if resp.status_code == 200 and len(text) > 200 and (
                            "sangshipian" in text or "丧尸片" in text):
                        self._route = idx
                        return text
                    last_err = "HTTP %s（内容校验未通过）" % resp.status_code
                except Exception as e:  # 连接被重置 / DNS 失败 / 超时
                    last_err = "%s: %s" % (type(e).__name__, e)
                    if idx == 0 and not self._dns_patched:
                        # 本地 DNS 可能被污染，先补一次 DoH 解析再重试
                        if self._install_dns_patch([self.SNI_HOST, self.SITE_HOST]):
                            continue
            logger.warning("站点访问失败（%s），重试第 %s 次", last_err, attempt + 1)
            time.sleep(0.4)
        logger.error("无法访问 www.sangshipian.com（最后错误：%s）。"
                     "如果浏览器也打不开，说明当前网络屏蔽了该站，请换网络或使用代理。", last_err)
        return ""

    def _get_html(self, path_or_url, use_cache=True, timeout=15):
        """站内页面统一入口，带短时缓存。"""
        url = self._canonical(path_or_url)
        if not url:
            return ""
        if use_cache:
            hit = self._page_cache.get(url)
            if hit and time.time() - hit[0] < self._cache_ttl:
                return hit[1]
        html = self._site_get(url, timeout=timeout)
        if html:
            self._page_cache[url] = (time.time(), html)
            if len(self._page_cache) > 120:
                for k in sorted(self._page_cache, key=lambda x: self._page_cache[x][0])[:40]:
                    self._page_cache.pop(k, None)
        return html

    def _external_get(self, url, timeout=10, headers=None):
        """站外地址（m3u8 / 图片）直连。"""
        h = {"User-Agent": self.USER_AGENT, "Referer": self.BASE_URL + "/"}
        if headers:
            h.update(headers)
        try:
            resp = self.session.get(url, headers=h, timeout=timeout, verify=False)
            return resp
        except Exception as e:
            logger.debug("外部请求失败 %s: %s", url, e)
            return None

    # ================================================================ 首页
    def _get_filters(self):
        year_opts = [{"n": "全部", "v": ""}]
        now = datetime.datetime.now().year
        for y in range(now, 2013, -1):
            year_opts.append({"n": str(y), "v": str(y)})
        for name, val in self.YEAR_EXTRA:
            year_opts.append({"n": name, "v": val})

        filters = [
            {"key": "class", "name": "类型",
             "value": [{"n": "全部", "v": ""}] + [{"n": n, "v": v} for n, v in self.CLASS_OPTIONS]},
            {"key": "area", "name": "地区",
             "value": [{"n": "全部", "v": ""}] + [{"n": n, "v": v} for n, v in self.AREA_OPTIONS]},
            {"key": "year", "name": "年代", "value": year_opts},
            {"key": "order", "name": "排序",
             "value": [{"n": "默认", "v": ""}] + [{"n": n, "v": v} for n, v in self.ORDER_OPTIONS]},
        ]
        return {cid: filters for cid in self.CATEGORY_MAP}

    def homeContent(self, filter=False):
        classes = [{"type_id": cid, "type_name": info["name"]}
                   for cid, info in self.CATEGORY_MAP.items()]
        videos = []
        try:
            html = self._get_html("/")
            videos = self._parse_video_list(html)
        except Exception as e:
            logger.error("首页解析失败: %s", e)
        if not videos:
            # 首页异常时用三个频道第一页兜底，保证有数据
            for cid, info in self.CATEGORY_MAP.items():
                try:
                    html = self._get_html(self._build_category_url(cid, 1, {}), timeout=12)
                    videos.extend(self._parse_video_list(html))
                except Exception:
                    continue
            seen = set()
            dedup = []
            for v in videos:
                if v["vod_id"] not in seen:
                    seen.add(v["vod_id"])
                    dedup.append(v)
            videos = dedup
        return {"class": classes, "filters": self._get_filters(), "list": videos}

    def homeVideoContent(self):
        return {"list": self.homeContent().get("list", [])}

    # ================================================================ 分类
    def _filter_values(self, ext):
        """把筛选 ext 里的值映射到站点 URL 字段位置（已做字符白名单清洗）。"""
        values = {}
        ext = ext if isinstance(ext, dict) else {}
        for idx, (en_key, cn_key) in self.FILTER_INDEX.items():
            val = ext.get(en_key) or ext.get(cn_key) or ""
            # 只允许字母数字和逗号，避免拼出脏 URL
            values[idx] = re.sub(r"[^0-9A-Za-z,]", "", str(val))
        return values

    def _build_category_url(self, tid, page, ext):
        """站点分类地址：
        - 无筛选：/{prefix}{id}-page{N}.html   ← 只有这种地址页码真正生效
        - 有筛选：/{prefix}{id}-{class}-{lang}-{year}-{letter}-{order}-{area}-page{N}.html
        带筛选时站点会忽略 pageN（永远返回第 1 页），所以筛选只用第 1 页。
        """
        cat = self.CATEGORY_MAP.get(str(tid))
        if not cat:
            return ""
        page = max(1, self._to_int(page, 1))
        values = self._filter_values(ext)
        if not any(values.values()):
            return self._build_category_url_simple(tid, page)
        fields = [""] * 9
        fields[0] = str(tid)
        for idx, val in values.items():
            fields[idx] = val
        fields[8] = "page%d.html" % page
        return self.BASE_URL + cat["prefix"] + "-".join(fields)

    def _build_category_url_simple(self, tid, page):
        cat = self.CATEGORY_MAP.get(str(tid))
        if not cat:
            return ""
        return "%s%s%s-page%d.html" % (self.BASE_URL, cat["prefix"], tid, max(1, self._to_int(page, 1)))

    def categoryContent(self, tid, pg, filter, ext):
        tid = str(tid)
        page = self._to_int(pg, 1)
        if tid not in self.CATEGORY_MAP:
            return {"list": [], "page": page, "pagecount": 1, "limit": 20, "total": 0}
        ext = self._parse_ext(ext)
        has_filter = any(self._filter_values(ext).values())
        try:
            if has_filter:
                # 站点带筛选的地址不认页码（每页都是第 1 页），
                # 只取第 1 页并上报 pagecount=1，避免“翻页永远同一批内容”。
                html = self._get_html(self._build_category_url(tid, 1, ext), timeout=15)
                videos = self._parse_video_list(html)
                return {
                    "list": videos,
                    "page": 1,
                    "pagecount": 1,
                    "limit": 48,
                    "total": len(videos),
                }
            html = self._get_html(self._build_category_url_simple(tid, page), timeout=15)
            if not html and page > 1:
                # 偶发失败时退回第 1 页，至少别给空列表
                html = self._get_html(self._build_category_url_simple(tid, 1), timeout=15)
                page = 1
            videos = self._parse_video_list(html)
            pagecount = max(1, self._parse_pagecount(html))
            if pagecount <= 1:
                page = 1
            return {
                "list": videos,
                "page": page,
                "pagecount": pagecount,
                "limit": 48,
                "total": pagecount * 48 if pagecount > 1 else len(videos),
            }
        except Exception as e:
            logger.error("分类解析失败 tid=%s page=%s: %s", tid, page, e)
            return {"list": [], "page": page, "pagecount": 1, "limit": 20, "total": 0}

    def searchContent(self, key, quick=False, pg="1"):
        page = self._to_int(pg, 1)
        try:
            encoded = urllib.parse.quote(str(key).strip())
            html = self._get_html("/vod-search-wd-%s-page1.html" % encoded,
                                  use_cache=False, timeout=15)
            videos = self._parse_video_list(html)
            # 站点搜索地址里的 pageN 不生效（每页都是第 1 页），只报 1 页
            return {
                "list": videos,
                "page": 1,
                "pagecount": 1,
                "limit": 48,
                "total": len(videos),
            }
        except Exception as e:
            logger.error("搜索失败: %s", e)
            return {"list": [], "page": page, "pagecount": 1, "limit": 20, "total": 0}

    # ================================================================ 列表解析
    def _parse_video_list(self, html):
        if not html:
            return []
        videos = []
        seen = set()
        try:
            soup = BeautifulSoup(html, "html.parser")
        except Exception:
            return []
        for item in soup.find_all("li", class_=re.compile(r"fed-list-item")):
            link = item.find("a", href=re.compile(
                r"/(sangshidianying|sangshidianshiju|sangshidongman)/vod\d+\.html"))
            if not link:
                continue
            href = link.get("href", "")
            m = re.search(r"/(sangshidianying|sangshidianshiju|sangshidongman)/vod(\d+)\.html", href)
            if not m:
                continue
            cat_path, vid = m.group(1), m.group(2)
            cat_id = self.CAT_PATH.get(cat_path, "1")
            vod_id = "%s_%s" % (cat_id, vid)
            if vod_id in seen:
                continue

            title = ""
            title_link = item.find("a", class_="fed-list-title")
            if title_link:
                title = title_link.get_text(strip=True) or title_link.get("title", "")
            if not title:
                title = link.get("title", "") or link.get_text(strip=True)
            if not title or len(title) < 1:
                continue

            poster = ""
            pics = item.find("a", class_="fed-list-pics")
            if pics:
                poster = pics.get("data-original") or pics.get("data-src") or ""
                if not poster:
                    img = pics.find("img")
                    if img:
                        poster = img.get("data-original") or img.get("data-src") or img.get("src") or ""
            poster = self._canonical(poster) if poster else ""
            if poster and not poster.startswith("http"):
                poster = ""

            remarks = ""
            rem_span = item.find("span", class_="fed-list-remarks")
            if rem_span:
                remarks = rem_span.get_text(strip=True)
            score = ""
            score_span = item.find("span", class_="fed-list-score")
            if score_span:
                score = score_span.get_text(strip=True)
            if score and score not in ("0.0", "0"):
                remarks = ("%s %s分" % (remarks, score)).strip() if remarks else (score + "分")

            seen.add(vod_id)
            videos.append({
                "vod_id": vod_id,
                "vod_name": title,
                "vod_pic": poster,
                "vod_remarks": remarks,
            })
        return videos

    def _parse_pagecount(self, html):
        if not html:
            return 1
        try:
            soup = BeautifulSoup(html, "html.parser")
            pi = soup.find("div", class_="fed-page-info")
            if pi:
                m = re.search(r"(\d+)\s*/\s*(\d+)", pi.get_text(" ", strip=True))
                if m:
                    return max(1, int(m.group(2)))
            m = re.search(r"class=\"fed-page-info[^\"]*\"[^>]*>.*?(\d+)\s*/\s*(\d+)", html, re.S)
            if m:
                return max(1, int(m.group(2)))
            pages = [int(x) for x in re.findall(r"-page(\d+)\.html", html)]
            if pages:
                return max(pages)
        except Exception:
            pass
        return 1

    # ================================================================ 详情
    def detailContent(self, ids):
        try:
            if isinstance(ids, (list, tuple)):
                raw_ids = [str(x) for x in ids]
            else:
                raw_ids = [str(ids)]
            result = []
            for raw in raw_ids:
                item = self._detail_one(raw)
                if item:
                    result.append(item)
            return {"list": result}
        except Exception as e:
            logger.error("详情解析失败: %s", e)
            return {"list": []}

    def _detail_one(self, raw):
        raw = raw.strip()
        m = re.match(r"^(\d+)[_\-](\d+)$", raw)
        if m:
            cat_ids = [m.group(1)]
            vid = m.group(2)
        else:
            vid = re.sub(r"\D", "", raw) or raw
            cat_ids = ["1", "2", "3"]

        html = ""
        for cid in cat_ids:
            cat = self.CATEGORY_MAP.get(cid)
            if not cat:
                continue
            html = self._get_html("%svod%s.html" % (cat["prefix"], vid), timeout=15)
            if html and ("fed-main-info" in html or "fed-play-data" in html):
                break
            html = ""
        if not html:
            logger.warning("详情页为空: %s", raw)
            return None
        return self._parse_detail(html, raw, vid)

    def _parse_detail(self, html, vod_id, vid):
        soup = BeautifulSoup(html, "html.parser")

        title = ""
        h1 = soup.find("h1")
        if h1:
            title = h1.get_text(strip=True)
        if not title:
            og = soup.find("meta", property="og:title")
            if og:
                title = og.get("content", "") or ""

        poster = ""
        og_image = soup.find("meta", property="og:image")
        if og_image:
            poster = og_image.get("content", "") or ""
        if not poster:
            main = soup.find("div", class_=re.compile(r"fed-main"))
            if main:
                img = main.find("img")
                if img:
                    poster = img.get("data-original") or img.get("src") or ""
        poster = self._canonical(poster) if poster else ""

        info = soup.find("div", class_="fed-main-info")
        actor = director = type_name = area = year = lang = ""
        remarks = ""
        score = ""
        if info:
            for li in info.find_all("li"):
                text = li.get_text(" ", strip=True)
                m = re.match(r"^主演[：:]\s*(.+)$", text)
                if m:
                    actor = m.group(1).strip()
                    continue
                m = re.match(r"^导演[：:]\s*(.+)$", text)
                if m:
                    director = m.group(1).strip()
                    continue
                m = re.match(r"^分类[：:]\s*(.+)$", text)
                if m:
                    type_name = m.group(1).strip()
                    continue
                m = re.match(r"^地区[：:]\s*(.+)$", text)
                if m:
                    area = m.group(1).strip()
                    continue
                m = re.match(r"^年份[：:]\s*(\d{4})", text) or re.match(r"^年代[：:]\s*(\d{4})", text)
                if m:
                    year = m.group(1)
                    continue
                m = re.match(r"^语言[：:]\s*(.+)$", text)
                if m:
                    lang = m.group(1).strip()
            rem_span = info.find("span", class_="fed-list-remarks")
            if rem_span:
                remarks = rem_span.get_text(strip=True)
            sc_span = info.find("span", class_="fed-list-score")
            if sc_span:
                score = sc_span.get_text(strip=True)
            if not year:
                m = re.search(r"(\d{4})", info.get_text(" ", strip=True))
                if m:
                    year = m.group(1)

        content = self._parse_content(soup)
        lines = self._parse_play_lines(html)
        lines = self._order_lines(lines)

        play_from, play_url = [], []
        for ln in lines:
            eps = ln["eps"]
            if not eps:
                continue
            items = [f'{eps[ep][0]}${self._canonical(eps[ep][1])}' for ep in sorted(eps)]
            play_from.append(ln["name"] or "线路")
            play_url.append("#".join(items))

        vod = {
            "vod_id": vod_id,
            "vod_name": title,
            "vod_pic": poster,
            "type_name": type_name,
            "vod_year": year,
            "vod_area": area,
            "vod_lang": lang,
            "vod_remarks": remarks,
            "vod_actor": actor,
            "vod_director": director,
            "vod_content": content,
            "vod_score": score,
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }
        return vod

    def _parse_content(self, soup):
        """优先取“剧情介绍”分页里的完整简介，其次取页面上的剧情摘要。"""
        text = ""
        for blk in soup.find_all("div", class_="fed-play-data"):
            head = blk.find("li", class_="fed-tabs-btns")
            if head and head.get_text(strip=True) == "剧情介绍":
                box = blk.find("div", class_="fed-tabs-boxs") or blk
                text = box.get_text(" ", strip=True)
                break
        if not text:
            esan = soup.find("div", class_="fed-part-esan")
            if esan:
                text = esan.get_text(" ", strip=True)
            else:
                m = re.search(r"剧情[：:]\s*(.*?)(?:详细介绍|立即播放|你可能喜欢)", soup.get_text(" ", strip=True))
                if m:
                    text = m.group(1)
        if not text:
            return ""
        text = re.sub(r"^剧情[：:]\s*", "", text)
        # 去掉尾部的“，某某网 为您提供XXX剧情介绍.”
        text = re.sub(r"[,，]\s*[^,，。]{1,20}?\s*为您提供.*$", "", text)
        text = re.sub(r"\s*\.{2,}\s*", "", text)
        text = re.sub(r"(?:详细介绍|立即播放|你可能喜欢).*$", "", text)
        text = re.sub(r"[,，]\s*$", "", text)
        text = re.sub(r"\s+", " ", text).strip()
        return text

    # ---------------------------------------------------------------- 播放源
    def _parse_play_lines(self, html):
        """解析详情页/播放页里的线路与剧集。
        返回 [{'name': 线路名, 'sid': 线路号, 'eps': {集号: (集名, href)}}]
        """
        lines = []
        if not html:
            return lines
        soup = BeautifulSoup(html, "html.parser")
        for blk in soup.find_all("div", class_="fed-play-data"):
            head = blk.find("li", class_="fed-tabs-btns")
            if not head:
                continue
            name = head.get_text(strip=True)
            if name in ("剧情介绍", "立即播放"):
                continue
            ul = blk.find("ul", class_=re.compile(r"playlist")) or blk
            anchors = ul.find_all("a", href=re.compile(r"/play\d+-\d+-\d+\.html"))
            eps = {}
            sid = None
            for a in anchors:
                href = a.get("href", "")
                m = re.search(r"/play(\d+)-(\d+)-(\d+)\.html", href)
                if not m:
                    continue
                s, e = int(m.group(2)), int(m.group(3))
                sid = s
                ep_name = a.get_text(strip=True) or (
                    "正片" if e == 1 else "第%s集" % e)
                eps[e] = (ep_name, href)
            if eps:
                lines.append({"name": name, "sid": sid, "eps": eps})

        if not lines:
            # 结构变化兜底：直接按 sid 分组
            groups = {}
            for href, s, e in re.findall(r"(/[^\"'<>]*?/play(\d+)-(\d+)-(\d+)\.html)", html):
                groups.setdefault(int(s), {})[int(e)] = (
                    "正片" if int(e) == 1 else "第%s集" % e, href)
            for sid in sorted(groups):
                lines.append({"name": "线路%s" % sid, "sid": sid, "eps": groups[sid]})
        return lines

    def _order_lines(self, lines):
        """可用的线路排前面：危机云 → 学习到能播的线路 → 其它。"""
        def key(ln):
            name = ln.get("name") or ""
            learned = -self._good_lines.get(name, 0)
            try:
                pri = self.LINE_PRIORITY.index(name)
            except ValueError:
                pri = 99
            return (learned, pri)
        return sorted(lines, key=key)

    # ================================================================ 播放
    def playerContent(self, flag, id, vipFlags=None):
        try:
            page_url = self._canonical(id)
            if not page_url:
                return {}
            # 已经就是直链
            if self.isVideoFormat(page_url):
                return self._direct_payload(page_url, self.BASE_URL + "/")

            hit = self._play_cache.get(page_url)
            if hit and time.time() - hit[0] < 300:
                return hit[1]

            html = self._get_html(page_url, use_cache=False, timeout=15)
            if not html:
                return {}

            m3u8 = self._extract_m3u8(html)
            if m3u8 and self._probe_m3u8_bounded(m3u8):
                self._learn_line(flag, True)
                payload = self._direct_payload(m3u8, page_url)
                self._play_cache[page_url] = (time.time(), payload)
                return payload

            # 当前线路失效：并发探测同集其它线路
            worked = self._find_working_m3u8(page_url, html)
            if worked:
                url, referer = worked
                payload = self._direct_payload(url, referer)
                self._play_cache[page_url] = (time.time(), payload)
                return payload

            if m3u8:  # 探测失败但仍把地址交给播放器，可能只是探测超时
                return self._direct_payload(m3u8, page_url)

            # 最后兜底：交给 TVBox 的解析服务
            return {
                "parse": 1,
                "playUrl": "",
                "url": page_url,
                "header": json.dumps({
                    "User-Agent": self.USER_AGENT,
                    "Referer": self.BASE_URL + "/",
                }, ensure_ascii=False),
            }
        except Exception as e:
            logger.error("播放解析失败: %s", e)
            return {}

    def _direct_payload(self, url, referer):
        return {
            "parse": 0,
            "playUrl": "",
            "url": url,
            "header": json.dumps({
                "User-Agent": self.USER_AGENT,
                "Referer": referer or (self.BASE_URL + "/"),
            }, ensure_ascii=False),
        }

    def _learn_line(self, flag, ok):
        name = (flag or "").strip()
        if not name:
            return
        if ok:
            self._good_lines[name] = self._good_lines.get(name, 0) + 1

    def _extract_m3u8(self, html):
        """从播放页提取 m3u8 直链，兼容多种写法。"""
        if not html:
            return ""
        text = html.replace("\\/", "/").replace("\\u002F", "/").replace("\\u002f", "/")
        patterns = [
            r"var\s+url\s*=\s*[\"']([^\"']+)[\"']",
            r"<source[^>]+src=[\"']([^\"']+\.m3u8[^\"']*)[\"']",
            r"[\"']url[\"']\s*:\s*[\"']([^\"']+\.m3u8[^\"']*)[\"']",
            r"url\s*:\s*[\"']([^\"']+\.m3u8[^\"']*)[\"']",
            r"(https?://[^\s\"'<>]+\.m3u8[^\s\"'<>]*)",
        ]
        for pat in patterns:
            for m in re.finditer(pat, text):
                u = (m.group(1) or "").strip()
                if u.startswith("//"):
                    u = "https:" + u
                if u.startswith("http") and ".m3u8" in u:
                    return u
        return ""

    def _host_of(self, url):
        try:
            return (urlsplit(url).hostname or "").lower()
        except Exception:
            return ""

    def _is_dead_host(self, url):
        host = self._host_of(url)
        ts = self._dead_hosts.get(host)
        return bool(ts and time.time() - ts < 600)

    def _mark_dead(self, url):
        host = self._host_of(url)
        if host:
            self._dead_hosts[host] = time.time()

    def _probe_m3u8(self, url, timeout=3.5):
        """快速确认 m3u8 可访问（#EXTM3U 开头）。"""
        if not url:
            return False
        if self._is_dead_host(url):
            return False
        try:
            resp = self.session.get(url, timeout=timeout, verify=False,
                                    headers={"User-Agent": self.USER_AGENT,
                                             "Referer": self.BASE_URL + "/"})
            body = (resp.content or b"")[:32]
            if resp.status_code == 200 and body.lstrip().startswith(b"#EXTM3U"):
                return True
            if resp.status_code >= 400:
                self._mark_dead(url)
            return False
        except Exception:
            self._mark_dead(url)
            return False

    def _probe_m3u8_bounded(self, url, hard_timeout=3.5):
        """带硬超时的直链探测：某些失效域名 DNS 无响应，会把播放卡住十几秒。"""
        if not url or self._is_dead_host(url):
            return False
        ex = ThreadPoolExecutor(max_workers=1)
        fut = ex.submit(self._probe_m3u8, url)
        try:
            return fut.result(timeout=hard_timeout)
        except Exception:
            logger.debug("直链探测超时: %s", url[:80])
            return False
        finally:
            ex.shutdown(wait=False)

    def _sibling_candidates(self, page_url, html):
        """同集其它线路的播放页地址（按线路优先级排序）。"""
        cur = re.search(r"/play(\d+)-(\d+)-(\d+)\.html", page_url)
        if not cur:
            return []
        cur_sid, cur_ep = int(cur.group(2)), int(cur.group(3))
        lines = self._order_lines(self._parse_play_lines(html))
        cands = []
        seen = set()
        for ln in lines:
            sid = ln.get("sid")
            if sid is None or sid == cur_sid:
                continue
            eps = ln.get("eps") or {}
            entry = eps.get(cur_ep)
            if not entry and eps:  # 集数对不上时按位置兜底
                entry = eps[sorted(eps)[min(cur_ep - 1, len(eps) - 1)]]
            if not entry:
                continue
            url = self._canonical(entry[1])
            if url and url not in seen:
                seen.add(url)
                cands.append((ln.get("name") or "", url))
        return cands

    def _find_working_m3u8(self, page_url, html, budget=6):
        """并发探测其它线路，返回第一条可播放的 (m3u8, 播放页地址)。"""
        cands = self._sibling_candidates(page_url, html)[:budget]
        if not cands:
            return None

        def work(item):
            name, url = item
            h = self._get_html(url, use_cache=False, timeout=10)
            m = self._extract_m3u8(h) if h else ""
            if m and self._probe_m3u8_bounded(m, 4.0):
                return m, url, name
            return None

        pool = ThreadPoolExecutor(max_workers=min(4, len(cands)))
        futures = [pool.submit(work, c) for c in cands]
        try:
            for fut in as_completed(futures, timeout=15):
                try:
                    res = fut.result()
                except Exception:
                    continue
                if res:
                    self._learn_line(res[2], True)
                    for f in futures:
                        f.cancel()
                    return res[0], res[1]
        except Exception as e:
            logger.debug("并发探测线路失败: %s", e)
        finally:
            pool.shutdown(wait=False)  # 不等待慢线路，避免卡住播放
        return None

    # ================================================================ 工具
    def _to_int(self, value, default=1):
        try:
            n = int(re.sub(r"\D", "", str(value)) or 0)
            return n if n > 0 else default
        except Exception:
            return default


# ==================================================================== 自检
if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s - %(levelname)s - %(message)s")
    sp = Spider()

    print("=== 首页 ===")
    home = sp.homeContent()
    print("分类:", [(c["type_id"], c["type_name"]) for c in home.get("class", [])])
    print("筛选组:", [(f["name"], len(f["value"])) for f in home.get("filters", {}).get("1", [])])
    print("首页视频数:", len(home.get("list", [])))
    for v in home.get("list", [])[:3]:
        print("  ", v["vod_id"], v["vod_name"], "| 海报:", bool(v["vod_pic"]), "|", v["vod_remarks"])

    print("\n=== 分类（无筛选） ===")
    cate = sp.categoryContent("1", 1, 0, {})
    print("视频数:", len(cate.get("list", [])), "总页数:", cate.get("pagecount"))
    if cate.get("list"):
        print("  示例:", cate["list"][0]["vod_name"])

    print("\n=== 翻页检查（第 1/2/3 页内容必须不同） ===")
    for cid in ("1", "2", "3"):
        rows = []
        for pg in (1, 2, 3):
            r = sp.categoryContent(cid, pg, 0, {})
            first = r["list"][0]["vod_name"] if r["list"] else None
            rows.append((pg, len(r["list"]), r["pagecount"], first))
        if max(x[2] for x in rows) <= 1:
            print("  分类", cid, "单页（站点只有 1 页，正常）", rows[0])
            continue
        heads = {x[3] for x in rows if x[3]}
        print("  分类", cid, rows, "->",
              "OK 翻页有效" if len(heads) == len([x for x in rows if x[3]]) else "FAIL 各页重复")

    print("\n=== 分类（筛选：恐怖 + 美国 + 2024） ===")
    cate_f = sp.categoryContent("1", 1, 1, {"class": "5", "area": "meiguo", "year": "2024"})
    print("视频数:", len(cate_f.get("list", [])), "总页数:", cate_f.get("pagecount"))
    for v in cate_f.get("list", [])[:5]:
        print("  ", v["vod_name"], v["vod_remarks"])

    print("\n=== 分类（排序：按人气） ===")
    cate_s = sp.categoryContent("1", 1, 1, {"order": "hits"})
    print("视频数:", len(cate_s.get("list", [])), "前 3:",
          [v["vod_name"] for v in cate_s.get("list", [])[:3]])

    print("\n=== 搜索（僵尸） ===")
    res = sp.searchContent("僵尸", False, "1")
    print("结果数:", len(res.get("list", [])), "页数:", res.get("pagecount"))
    for v in res.get("list", [])[:3]:
        print("  ", v["vod_id"], v["vod_name"])

    # 详情 + 播放（电影）
    if cate_f.get("list"):
        vid = cate_f["list"][0]["vod_id"]
        print("\n=== 详情（%s） ===" % vid)
        d = sp.detailContent([vid])
        if d.get("list"):
            dd = d["list"][0]
            print("片名:", dd["vod_name"], "| 年份:", dd["vod_year"], "| 地区:", dd["vod_area"])
            print("分类:", dd["type_name"], "| 备注:", dd["vod_remarks"], "| 评分:", dd["vod_score"])
            print("简介:", (dd["vod_content"] or "")[:70])
            print("线路:", dd["vod_play_from"])
            first_line = dd["vod_play_from"].split("$$$")[0]
            first_url = dd["vod_play_url"].split("$$$")[0].split("#")[0].split("$", 1)[-1]
            print("\n=== 播放（%s） ===" % first_line)
            p = sp.playerContent(first_line, first_url, [])
            print("parse:", p.get("parse"), "| url:", (p.get("url") or "")[:90])
            if p.get("url") and p.get("parse") == 0:
                print("直链可播:", sp._probe_m3u8(p["url"]))
