# coding=utf-8
import re, json, time, base64, threading, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import requests
from base.spider import Spider

_API_HOSTS = ("https://a82o.j3mqn.com", "https://a64x.gbr2q.com")
_AES_KEY = b"B77A9FF7F323B5404902102257503C2F"
_AES_IV = b"B77A9FF7F323B540"
_IMG_KEY = b"46cc793c53dc451b"
_UA = "Mozilla/5.0 (Linux; Android 14; Redmi K70) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36"
_SITE = "https://www.ju1m1.com"
_LANDING_URL = "https://www.fi11.xyz/"  # 最新地址中转页，域名失效时从这里提新地址
_PAGE_LEN = 20
_COVER_PORT_RANGE = (10040, 10060)

_CATS = [
    ("new", "今日上新"), ("hot", "最热"), ("4", "国产"), ("gather", "合集"),
    ("11", "主播"), ("17", "日韩"), ("23", "欧美"), ("29", "动漫"),
    ("hotvip", "正在热播"),
    ("pay:3", "付费精选"), ("pay:4", "会员精选"), ("pkg", "量贩优选"),
    ("subj:72", "AI短剧"), ("subj:73", "绿帽NTR"), ("subj:71", "母狗SM"),
    ("subj:68", "网红情侣流出"), ("subj:67", "角色扮演"),
    ("subj:65", "人妻少妇"), ("subj:69", "反差婊"), ("subj:64", "精选AV"),
    ("subj:62", "热门吃瓜"), ("subj:11", "最美人妖"), ("subj:2", "黑白配"),
    ("tag:1", "传媒·兔子先生"), ("tag:11", "传媒·91制片厂"), ("tag:2", "传媒·麻豆传媒"),
    ("tag:3", "传媒·精东影业"), ("tag:4", "传媒·天美传媒"), ("tag:5", "传媒·蜜桃传媒"),
    ("tag:6", "传媒·星空传媒"),
    ("kw:枫花恋", "女优·枫花恋"), ("kw:白桃花", "女优·白桃花"), ("kw:三上悠亚", "女优·三上悠亚"),
    ("kw:葵司", "女优·葵司"), ("kw:河北彩花", "女优·河北彩花"),
]

# ---------------------------------------------------------------- AES
# _SBOX 在 _mul 之后生成，见下方
_RCON = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1b, 0x36, 0x6c, 0xd8, 0xab, 0x4d]

def _xtime(a):
    return ((a << 1) ^ 0x1b) & 0xff if a & 0x80 else (a << 1) & 0xff

def _mul(a, b):
    r = 0
    while b:
        if b & 1: r ^= a
        a = _xtime(a); b >>= 1
    return r

def _rotl(x, n): return ((x << n) | (x >> (8 - n))) & 0xff
_SBOX = []
for _x in range(256):
    _inv = 0
    if _x:
        _inv = next(_y for _y in range(1, 256) if _mul(_x, _y) == 1)
    _SBOX.append(_inv ^ _rotl(_inv, 1) ^ _rotl(_inv, 2) ^ _rotl(_inv, 3) ^ _rotl(_inv, 4) ^ 0x63)
_INV_SBOX = [0] * 256
for _i, _v in enumerate(_SBOX):
    _INV_SBOX[_v] = _i

class _PureAES:
    def __init__(self, key):
        self.nk = len(key) // 4; self.nr = self.nk + 6
        w = [list(key[i * 4:(i + 1) * 4]) for i in range(self.nk)]
        for i in range(self.nk, 4 * (self.nr + 1)):
            t = list(w[i - 1])
            if i % self.nk == 0:
                t = t[1:] + t[:1]; t = [_SBOX[x] for x in t]; t[0] ^= _RCON[i // self.nk - 1]
            elif self.nk > 6 and i % self.nk == 4:
                t = [_SBOX[x] for x in t]
            w.append([w[i - self.nk][j] ^ t[j] for j in range(4)])
        self.w = w
    def _add_rk(self, s, rnd):
        for c in range(4):
            for r in range(4): s[r][c] ^= self.w[rnd * 4 + c][r]
    def _sub(self, s, inv=False):
        box = _INV_SBOX if inv else _SBOX
        for r in range(4):
            for c in range(4): s[r][c] = box[s[r][c]]
    def _shift(self, s, inv=False):
        for r in range(1, 4):
            s[r] = s[r][-r:] + s[r][:-r] if inv else s[r][r:] + s[r][:r]
    def _mix(self, s, inv=False):
        for c in range(4):
            a = [s[r][c] for r in range(4)]
            if inv:
                s[0][c] = _mul(a[0], 14) ^ _mul(a[1], 11) ^ _mul(a[2], 13) ^ _mul(a[3], 9)
                s[1][c] = _mul(a[0], 9) ^ _mul(a[1], 14) ^ _mul(a[2], 11) ^ _mul(a[3], 13)
                s[2][c] = _mul(a[0], 13) ^ _mul(a[1], 9) ^ _mul(a[2], 14) ^ _mul(a[3], 11)
                s[3][c] = _mul(a[0], 11) ^ _mul(a[1], 13) ^ _mul(a[2], 9) ^ _mul(a[3], 14)
            else:
                s[0][c] = _mul(a[0], 2) ^ _mul(a[1], 3) ^ a[2] ^ a[3]
                s[1][c] = a[0] ^ _mul(a[1], 2) ^ _mul(a[2], 3) ^ a[3]
                s[2][c] = a[0] ^ a[1] ^ _mul(a[2], 2) ^ _mul(a[3], 3)
                s[3][c] = _mul(a[0], 3) ^ a[1] ^ a[2] ^ _mul(a[3], 2)
    def _block(self, blk, dec=False):
        s = [[blk[4 * c + r] for c in range(4)] for r in range(4)]
        if not dec:
            self._add_rk(s, 0)
            for rnd in range(1, self.nr):
                self._sub(s); self._shift(s); self._mix(s); self._add_rk(s, rnd)
            self._sub(s); self._shift(s); self._add_rk(s, self.nr)
        else:
            self._add_rk(s, self.nr)
            for rnd in range(self.nr - 1, 0, -1):
                self._shift(s, True); self._sub(s, True); self._add_rk(s, rnd); self._mix(s, True)
            self._shift(s, True); self._sub(s, True); self._add_rk(s, 0)
        return bytes(s[r][c] for c in range(4) for r in range(4))
    def encrypt_block(self, blk): return self._block(blk)
    def decrypt_block(self, blk): return self._block(blk, True)

def _pkcs7_pad(data):
    n = 16 - len(data) % 16
    return data + bytes([n]) * n

def _strip_pad(data):
    if not data: return data
    n = data[-1]
    if 1 <= n <= 16 and data[-n:] == bytes([n]) * n: return data[:-n]
    return data.rstrip(b"\x00")

try:
    from Crypto.Cipher import AES as _CryptoAES
    from Crypto.Util.Padding import pad as _crypto_pad
    def _aes_cbc_encrypt(key, iv, data):
        return _CryptoAES.new(key, _CryptoAES.MODE_CBC, iv).encrypt(_crypto_pad(data, 16))
    def _aes_ecb_decrypt(key, data):
        return _CryptoAES.new(key, _CryptoAES.MODE_ECB).decrypt(data)
    _USE_CRYPTO = True
except Exception:
    def _aes_cbc_encrypt(key, iv, data):
        a, out, prev, data = _PureAES(key), b"", iv, _pkcs7_pad(data)
        for i in range(0, len(data), 16):
            ct = a.encrypt_block(bytes(x ^ y for x, y in zip(data[i:i + 16], prev)))
            out += ct; prev = ct
        return out
    def _aes_ecb_decrypt(key, data):
        a, out = _PureAES(key), b""
        for i in range(0, len(data), 16): out += a.decrypt_block(data[i:i + 16])
        return out
    _USE_CRYPTO = False

def _aes_b64(plain):
    if isinstance(plain, str): plain = plain.encode("utf-8")
    return base64.b64encode(_aes_cbc_encrypt(_AES_KEY, _AES_IV, plain)).decode("ascii")

def _decrypt_cover_bytes(raw):
    if not raw: return None
    try:
        text = raw.decode("ascii").strip(); text += "=" * (-len(text) % 4)
        data = base64.b64decode(text)
    except Exception:
        data = raw
    if len(data) % 16: return None
    try: pt = _strip_pad(_aes_ecb_decrypt(_IMG_KEY, data))
    except Exception: return None
    if pt[:2] == b"\xff\xd8": return pt
    try: s = pt.decode("utf-8", "ignore")
    except Exception: return None
    if s.startswith("data:image"):
        try: img = base64.b64decode(s.partition(",")[2].strip())
        except Exception: return None
        return img
    return None

# ---------------------------------------------------------------- 本机服务：封面解密 / HLS 转播
_COVER_CACHE, _COVER_LOCK = {}, threading.Lock()
_COVER_STATE = {"port": 0, "server": None}

def _http_get_bytes(url, timeout=25):
    try:
        r = requests.get(url, headers={"User-Agent": _UA}, timeout=timeout)
        if r.status_code == 200: return r.content
    except Exception: pass
    try:
        req = urllib.request.Request(url, headers={"User-Agent": _UA})
        with urllib.request.urlopen(req, timeout=timeout) as resp: return resp.read()
    except Exception: return None

def _abs_url(base, ref): return urllib.parse.urljoin(base, ref)

def _fetch_cover(url):
    raw = _http_get_bytes(url, timeout=20)
    if raw is None:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": _UA, "Referer": _SITE + "/home"})
            with urllib.request.urlopen(req, timeout=20) as resp: raw = resp.read()
        except Exception: raw = None
    return _decrypt_cover_bytes(raw)

def _site_reachable(url, timeout=3):
    try:
        r = requests.get(url + "/home", headers={"User-Agent": _UA}, timeout=timeout)
        return r.status_code == 200 and "nasuiyile" in r.text
    except Exception:
        return False

def _resolve_latest_site():
    try:
        raw = _http_get_bytes(_LANDING_URL, timeout=3)
        if not raw: return None
        html = raw.decode("utf-8", "ignore")
        m = re.search(r"window\.location\.href\s*=\s*['\"](https?://[^'\"]+)['\"]", html)
        if m:
            raw = _http_get_bytes(m.group(1), timeout=3)
            if not raw: return None
            html = raw.decode("utf-8", "ignore")
        m = re.search(r'data-clipboard-text\s*=\s*"(https?://[a-zA-Z0-9.-]+)"', html)
        if m: return m.group(1).rstrip("/")
        m = re.search(r"最新地址[^<]{0,60}(https?://[a-zA-Z0-9.-]+)", html)
        if m: return m.group(1).rstrip("/")
    except Exception:
        pass
    return None

class _LocalHandler(BaseHTTPRequestHandler):
    def log_message(self, *args): pass
    def _fail(self, code, body=b""):
        try:
            self.send_response(code); self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body))); self.end_headers()
            if body: self.wfile.write(body)
        except Exception: pass
    def _send_bytes(self, body, ctype):
        try:
            self.send_response(200); self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-cache"); self.send_header("Content-Length", str(len(body)))
            self.end_headers(); self.wfile.write(body)
        except Exception: pass
    def _serve_cover(self, qs):
        url = (qs.get("u") or [""])[0]
        if not url: return self._fail(400, b"missing u")
        img = _COVER_CACHE.get(url)
        if img is None:
            img = _fetch_cover(url)
            if img:
                with _COVER_LOCK:
                    if len(_COVER_CACHE) > 200: _COVER_CACHE.clear()
                    _COVER_CACHE[url] = img
        if not img: return self._fail(502, b"cover failed")
        self._send_bytes(img, "image/jpeg")
    def _serve_play(self, qs):
        master = (qs.get("u") or [""])[0]
        if not master: return self._fail(400, b"missing u")
        base_local = "http://127.0.0.1:%d" % _COVER_STATE["port"]
        mraw = _http_get_bytes(master)
        if not mraw: return self._fail(502, b"master failed")
        mtext = mraw.decode("utf-8", "ignore")
        variant_ref = next((l.strip() for l in mtext.splitlines() if l.strip() and not l.strip().startswith("#") and ".m3u8" in l), None)
        if not variant_ref:
            vtext, vbase = mtext, master
        else:
            vurl = _abs_url(master, variant_ref); vraw = _http_get_bytes(vurl)
            if not vraw: return self._fail(502, b"variant failed")
            vtext, vbase = vraw.decode("utf-8", "ignore"), vurl
        out = []
        for line in vtext.splitlines():
            s = line.strip()
            if s.startswith("#EXT-X-KEY"):
                m = re.search(r'URI="([^"]+)"', s)
                if m: s = s[:m.start(1)] + base_local + "/key?u=" + urllib.parse.quote(_abs_url(vbase, m.group(1)), safe="") + s[m.end(1):]
                out.append(s)
            elif s and not s.startswith("#"):
                out.append(base_local + "/seg?u=" + urllib.parse.quote(_abs_url(vbase, s), safe=""))
            else: out.append(line)
        self._send_bytes(("\n".join(out) + "\n").encode("utf-8"), "application/vnd.apple.mpegurl")
    def _serve_file(self, qs, timeout, ctype):
        url = (qs.get("u") or [""])[0]
        if not url: return self._fail(400, b"missing u")
        data = _http_get_bytes(url, timeout=timeout)
        if data is None: return self._fail(502, b"failed")
        self._send_bytes(data, ctype)
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path); qs = urllib.parse.parse_qs(parsed.query)
        if parsed.path == "/cover": self._serve_cover(qs)
        elif parsed.path == "/play.m3u8": self._serve_play(qs)
        elif parsed.path == "/seg": self._serve_file(qs, 30, "video/MP2T")
        elif parsed.path == "/key": self._serve_file(qs, 15, "application/octet-stream")
        else: self._fail(404, b"not found")

def _start_cover_server():
    with _COVER_LOCK:
        if _COVER_STATE["port"]: return int(_COVER_STATE["port"])
        for port in range(_COVER_PORT_RANGE[0], _COVER_PORT_RANGE[1]):
            try: server = ThreadingHTTPServer(("127.0.0.1", port), _LocalHandler)
            except OSError: continue
            server.daemon_threads = True
            threading.Thread(target=server.serve_forever, daemon=True).start()
            _COVER_STATE["port"] = port; _COVER_STATE["server"] = server
            return port
    return 0

# ---------------------------------------------------------------- 工具
def _fmt_len(sec):
    try: sec = int(sec)
    except Exception: return ""
    if sec <= 0: return ""
    m, s = divmod(sec, 60); h, m = divmod(m, 60)
    return ("%d:%02d:%02d" % (h, m, s)) if h else ("%02d:%02d" % (m, s))

def _fmt_num(n):
    try: n = int(n)
    except Exception: return ""
    return "%.1f万" % (n / 10000.0) if n >= 10000 else str(n)

def _is_no_preview_cover(cover):
    return bool(cover and re.search(r"/aes/cover/video/[0-9a-f]{32}\.aes", cover))

class Spider(Spider):
    def getName(self): return "含羞草"
    def init(self, extend=""):
        self._sess = requests.Session()
        self._host_idx = 0
        self._cover_port = _start_cover_server()
        self._site = _SITE
        self._site_checked = False
        try: self._ensure_site()
        except Exception: pass
        return {"code": 0, "msg": "init ok"}
    def _ensure_site(self):
        if self._site_checked: return self._site
        self._site_checked = True
        if not _site_reachable(_SITE):
            latest = None
            for _ in range(2):
                latest = _resolve_latest_site()
                if latest: break
            if latest: self._site = latest
        return self._site
    def _headers(self, referer):
        return {"User-Agent": _UA, "Content-Type": "application/json", "Origin": getattr(self, "_site", _SITE),
                "Referer": referer, "source": "4", "Did": "1"}
    def _post(self, path, body, referer=_SITE + "/home"):
        payload = {"endata": _aes_b64(json.dumps(body, separators=(",", ":"), ensure_ascii=False)),
                   "ents": _aes_b64(str(int(time.time()) - 28800))}
        for _ in range(2):
            base = _API_HOSTS[self._host_idx % len(_API_HOSTS)]; self._host_idx += 1
            try:
                r = self._sess.post(base + path, json=payload, headers=self._headers(referer), timeout=20)
                if r.status_code == 200: return r.json()
            except Exception: continue
        return {}
    def _pic(self, aes_url):
        if not aes_url or not self._cover_port: return ""
        return "http://127.0.0.1:%d/cover?u=%s" % (self._cover_port, urllib.parse.quote(aes_url, safe=""))
    def _vod(self, v):
        vid, name = v.get("id"), (v.get("name") or "").strip()
        if not vid or not name: return None
        remarks = _fmt_len(v.get("length")); see = _fmt_num(v.get("seeCount"))
        if see: remarks = (remarks + " · " + see + "次") if remarks else (see + "次")
        return {"vod_id": str(vid), "vod_name": name, "vod_pic": self._pic(v.get("coverImgUrl") or ""), "vod_remarks": remarks}
    def _list(self, items, drop_no_preview=True):
        out, seen = [], set()
        for v in items or []:
            if drop_no_preview and _is_no_preview_cover(v.get("coverImgUrl") or ""): continue
            item = self._vod(v)
            if item and item["vod_id"] not in seen: seen.add(item["vod_id"]); out.append(item)
        return out
    def _pack(self, items, id_key, prefix):
        out, seen = [], set()
        for g in items or []:
            try: pid = int(g.get(id_key) or 0)
            except Exception: continue
            if not pid or pid in seen: continue
            seen.add(pid)
            name = (g.get("name") or "").strip()
            if not name: continue
            cnt = g.get("videoCount"); remarks = "%s 个视频" % int(cnt) if cnt else ""
            out.append({"vod_id": "%s:%d" % (prefix, pid), "vod_name": name,
                        "vod_pic": self._pic(g.get("coverImgUrl") or ""), "vod_remarks": remarks})
        return out
    def _page(self, path, body, pg, length=_PAGE_LEN, key="list", fn=None, drop=True, referer=None):
        referer = referer or getattr(self, "_site", _SITE) + "/home"
        d = self._post(path, body, referer); data = d.get("data") or {}
        try: total = int(data.get("count") or 0)
        except Exception: total = 0
        pagecount = (total + length - 1) // length if total else 1
        items = data.get(key) or []
        if key == "infos":
            try: items = sorted(items, key=lambda v: int(v.get("hot") or 0), reverse=True)
            except Exception: pass
        fn = fn or self._list
        return {"list": fn(items, drop) if fn == self._list else fn(items),
                "page": pg, "pagecount": min(pagecount, 500), "limit": 90, "total": total}
    def homeContent(self, filter):
        return {"class": [{"type_id": tid, "type_name": name} for tid, name in _CATS], "list": [], "filters": {}}
    def homeVideoContent(self):
        return {"list": []}
    def categoryContent(self, tid, pg, filter, extend):
        try: pg = int(pg)
        except Exception: pg = 1
        pg = max(pg, 1); tid = str(tid)
        if tid == "gather":
            return self._page("/gather/getList", {"page": pg, "length": _PAGE_LEN, "gatherType": 1}, pg,
                              fn=lambda items: self._pack(items, "gatherId", "gather"))
        if tid == "pkg":
            return self._page("/videoPackage/getList", {"page": pg, "length": _PAGE_LEN}, pg,
                              fn=lambda items: self._pack(items, "videoPackageId", "pkg"))
        if tid == "hotvip":
            return self._page("/videos/getList", {"page": pg, "length": _PAGE_LEN, "orderType": 2, "payType": [4]}, pg)
        if tid.startswith("pay:"):
            try: pay_type = int(tid[4:])
            except Exception: pay_type = 3
            return self._page("/videos/getList", {"page": pg, "length": _PAGE_LEN, "payType": [pay_type], "orderType": 1}, pg)
        if tid.startswith("tag:"):
            return self._page("/videos/getList", {"page": pg, "length": _PAGE_LEN, "tagId": int(tid[4:] or 0), "orderType": 1}, pg)
        if tid.startswith("type:"):
            return self._page("/videos/getList", {"page": pg, "length": _PAGE_LEN, "typeId": int(tid[5:] or 0), "orderType": 1}, pg)
        if tid.startswith("subj:"):
            try: sid = int(tid[5:])
            except Exception: return {"list": []}
            return self._page("/videos/getList", {"subjectId": sid, "page": pg, "length": 12, "orderType": 2}, pg, length=12, drop=False)
        if tid.startswith("kw:"):
            return self._page("/base/globalSearch", {"key": tid[3:], "page": pg, "length": _PAGE_LEN, "type": 1}, pg, key="infos", drop=False)
        body = {"page": pg, "length": _PAGE_LEN, "orderType": 2 if tid == "hot" else 1}
        if tid not in ("new", "hot"):
            try: body["typeId"] = int(tid)
            except Exception: body["typeId"] = 0
        return self._page("/videos/getList", body, pg)
    def _pack_detail(self, raw, prefix, path, key):
        try: pid = int(raw.split(":", 1)[1])
        except Exception: return {"list": []}
        d = self._post(path, {key: pid}); info = (d.get("data") or {}).get("info") or {}
        if not info: return {"list": []}
        eps = []
        for v in info.get("videos") or []:
            if prefix == "gather" and _is_no_preview_cover(v.get("coverImgUrl") or ""): continue
            try: vid = int(v.get("id") or 0)
            except Exception: continue
            if vid: eps.append("%s$%d" % ((v.get("name") or "").strip() or "视频%d" % vid, vid))
        if not eps: return {"list": []}
        cnt = info.get("videoCount")
        return {"list": [{"vod_id": raw, "vod_name": (info.get("name") or "").strip(),
                          "vod_pic": self._pic(info.get("coverImgUrl") or ""),
                          "vod_remarks": "共 %s 个视频" % int(cnt) if cnt else "",
                          "vod_content": (info.get("description") or "").strip(),
                          "vod_play_from": "含羞草", "vod_play_url": "#".join(eps)}]}
    def detailContent(self, ids):
        raw = str(ids[0]).strip()
        if raw.startswith("gather:"): return self._pack_detail(raw, "gather", "/gather/getDetail", "gatherId")
        if raw.startswith("pkg:"): return self._pack_detail(raw, "pkg", "/videoPackage/getDetail", "videoPackageId")
        try: vid = int(raw)
        except Exception: return {"list": []}
        d = self._post("/videos/getInfo", {"videoId": vid}, getattr(self, "_site", _SITE) + "/play/video/%d" % vid)
        data, info = d.get("data") or {}, (d.get("data") or {}).get("info") or {}
        if not info: return {"list": []}
        remarks = []
        length = _fmt_len(info.get("length"))
        if length: remarks.append("时长 " + length)
        see = _fmt_num(info.get("seeCount"))
        if see: remarks.append("播放 " + see)
        like = _fmt_num(info.get("likeCount"))
        if like: remarks.append("点赞 " + like)
        if info.get("isVip"): remarks.append("VIP")
        elif info.get("point"): remarks.append("付费 %s钻" % info.get("point"))
        if not data.get("canPlay") and not data.get("canPrePlay"): remarks.append("无试看·暂不能播")
        return {"list": [{"vod_id": str(vid), "vod_name": (info.get("name") or "").strip(),
                          "vod_pic": self._pic(info.get("coverImgUrl") or info.get("coverImgUrlVertical") or ""),
                          "type_name": (info.get("typeName") or "").strip(),
                          "vod_tag": (info.get("tags") or "").strip(), "vod_remarks": " · ".join(remarks),
                          "vod_actor": "", "vod_director": "",
                          "vod_content": (info.get("description") or "").strip(),
                          "vod_play_from": "含羞草", "vod_play_url": "播放$%d" % vid}]}
    def _play_url(self, cdn_url):
        if not cdn_url or not cdn_url.startswith("http"): return ""
        if self._cover_port:
            return "http://127.0.0.1:%d/play.m3u8?u=%s" % (self._cover_port, urllib.parse.quote(cdn_url, safe=""))
        return cdn_url
    def playerContent(self, flag, id, vipFlags):
        try: vid = int(str(id).strip().split("$")[-1])
        except Exception: return {"parse": 1, "url": "", "header": ""}
        referer = getattr(self, "_site", _SITE) + "/play/video/%d" % vid
        info = (self._post("/videos/getInfo", {"videoId": vid}, referer).get("data") or {})
        if info.get("canPlay"):
            url = ((self._post("/videos/v2/getUrl", {"videoId": vid}, referer).get("data") or {}).get("url") or "").strip()
            if url.startswith("http"): return {"parse": 0, "url": self._play_url(url), "header": ""}
        if info.get("canPrePlay"):
            url = ((self._post("/videos/getPreUrl", {"videoId": vid}, referer).get("data") or {}).get("url") or "").strip()
            if url.startswith("http"):
                url = re.sub(r"start=\d+&end=\d+&", "start=0&end=9999&", url)
                return {"parse": 0, "url": self._play_url(url), "header": ""}
        self._ensure_site()
        return {"parse": 1, "url": self._site + "/play/video/%d" % vid, "header": ""}
    def searchContent(self, key, quick, pg):
        try: pg = int(pg)
        except Exception: pg = 1
        pg = max(pg, 1); key = (key or "").strip()
        if not key: return {"list": []}
        return self._page("/base/globalSearch", {"key": key, "page": pg, "length": _PAGE_LEN, "type": 1}, pg, key="infos", drop=True)
