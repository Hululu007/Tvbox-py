# coding=utf-8
# 潮流AV (18AV family, mjv011.com etc.) - converted from 魔蚁TV chaoliu.idjplugin v1.3.5
# List: /zh/{cat}_list/all/{page}.html, search: /zh/fc_search/all/{kw}/{page}.html
# Detail: /zh/{cat}_content/{id}/{slug}.html, mvarr[...] holds encrypted play id
# Play id decode: split by chr(base+97), parseInt(base) xor -> base64 -> AES-128-CBC
#   key/iv/base/xor from page vars argdeqweqweqwe/hdddedg252/hcdeedg252/hadeedg252
# Then GET /js/player/play.php?numresolution={res}&id={decoded} -> src:'...m3u8'
# Age gate cookie: YES_Eighteen=IamOverEighteenYearsOld; mirrors mjv001-015 rotate on block
import re, html, json, base64, requests, urllib.parse
from base.spider import Spider

SITES = ["https://mjv011.com","https://mjv001.com","https://mjv012.com","https://mjv013.com",
         "https://mjv009.com","https://mjv010.com","https://mjv002.com","https://mjv003.com",
         "https://mjv004.com","https://mjv005.com","https://mjv006.com","https://mjv007.com",
         "https://mjv008.com","https://mjv014.com","https://mjv015.com"]
CATS = [("chinese","中文字幕"),("censored","有碼AV"),("uncensored","無碼AV"),
        ("reducing-mosaic","無碼破解"),("amateurjav","素人AV"),("dt","國產自拍"),
        ("animation","H動畫"),("CensoredAnimation","H有碼動畫"),
        ("UncensoredAnimation","H無碼動畫"),("tdAnimation","H_3D動畫")]

# ---- pure-python AES-128 CBC decrypt (no pycryptodome dependency) ----
_SBOX = []
def _init_sbox():
    if _SBOX: return
    p = q = 1
    sbox = [0]*256
    while True:
        p = p ^ ((p << 1) & 0xff) ^ (0x1b if p & 0x80 else 0)
        q ^= (q << 1) & 0xff; q ^= (q << 2) & 0xff; q ^= (q << 4) & 0xff
        q &= 0xff
        if q & 0x80: q ^= 0x09
        x = q
        s = x
        for _ in range(4):
            x = ((x << 1) | (x >> 7)) & 0xff
            s ^= x
        sbox[p] = (s ^ 0x63) & 0xff
        if p == 1: break
    sbox[0] = 0x63
    _SBOX.extend(sbox)
def _aes_decrypt_block(block, round_keys):
    _init_sbox()
    inv = [0]*256
    for i, v in enumerate(_SBOX): inv[v] = i
    def add_rk(state, rk):
        return [b ^ rk[i] for i, b in enumerate(state)]
    def sub_bytes(state):
        return [inv[b] for b in state]
    def shift_rows(s):
        return [s[0],s[13],s[10],s[7], s[4],s[1],s[14],s[11],
                s[8],s[5],s[2],s[15], s[12],s[9],s[6],s[3]]
    def xtime(a):
        return ((a << 1) ^ 0x1b) & 0xff if a & 0x80 else (a << 1) & 0xff
    def mul(a, b):
        r = 0
        while b:
            if b & 1: r ^= a
            a = xtime(a); b >>= 1
        return r
    def inv_mix(s):
        out = [0]*16
        for c in range(4):
            a = s[c*4:c*4+4]
            out[c*4+0] = mul(a[0],14) ^ mul(a[1],11) ^ mul(a[2],13) ^ mul(a[3],9)
            out[c*4+1] = mul(a[0],9) ^ mul(a[1],14) ^ mul(a[2],11) ^ mul(a[3],13)
            out[c*4+2] = mul(a[0],13) ^ mul(a[1],9) ^ mul(a[2],14) ^ mul(a[3],11)
            out[c*4+3] = mul(a[0],11) ^ mul(a[1],13) ^ mul(a[2],9) ^ mul(a[3],14)
        return out
    state = add_rk(list(block), round_keys[10])
    for rnd in range(9, 0, -1):
        state = shift_rows(state)
        state = sub_bytes(state)
        state = add_rk(state, round_keys[rnd])
        state = inv_mix(state)
    state = shift_rows(state)
    state = sub_bytes(state)
    state = add_rk(state, round_keys[0])
    return bytes(state)
def _aes_cbc_decrypt(data, key, iv):
    _init_sbox()
    # key expansion (AES-128)
    w = list(key)
    rcon = [1,2,4,8,16,32,64,128,27,54]
    for i in range(4, 44):
        temp = w[(i-1)*4:i*4]
        if i % 4 == 0:
            temp = temp[1:] + temp[:1]
            temp = [_SBOX[b] for b in temp]
            temp[0] ^= rcon[i//4 - 1]
        w.extend([w[(i-4)*4+j] ^ temp[j] for j in range(4)])
    round_keys = [w[i*16:(i+1)*16] for i in range(11)]
    out = b""
    prev = iv
    for off in range(0, len(data) - 15, 16):
        blk = data[off:off+16]
        dec = _aes_decrypt_block(blk, round_keys)
        out += bytes(dec[i] ^ prev[i] for i in range(16))
        prev = blk
    if out:
        pad = out[-1]
        if 0 < pad <= 16 and pad <= len(out):
            out = out[:-pad]
    return out

class Spider(Spider):
    def getName(self): return "潮流AV"
    def init(self, extend=""):
        self.sites = SITES[:]
        self.site_idx = 0
        self.host = self.sites[0]
        self.ua = "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36"
        self.session = requests.Session()
        self.cache = {}
        self.headers = {"User-Agent": self.ua,
                        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
                        "Accept-Language": "zh-CN,zh;q=0.9,ja;q=0.6,en;q=0.5",
                        "X-Requested-With": "XMLHttpRequest",
                        "Cookie": "YES_Eighteen=IamOverEighteenYearsOld"}
    def _abs(self, u):
        u = (u or "").strip()
        if not u: return ""
        if u.startswith("//"): return "https:" + u
        if re.match(r"https?:", u, re.I): return u
        if u.startswith("/"): return self.host + u
        return self.host + "/" + u
    def _is_gate(self, t):
        if not t or len(t) >= 12000: return False
        return "scale_content" in t or "IamOverEighteenYearsOld" in t or "Eighteen_declaration" in t
    def _get(self, path, referer=None):
        # rotate mirrors on block/gate/empty, like original plugin
        last = ""
        for attempt in range(len(self.sites) + 3):
            url = path if re.match(r"https?:", path, re.I) else self.host + path
            if url in self.cache:
                return self.cache[url]
            try:
                h = dict(self.headers)
                h["Referer"] = referer or (self.host + "/")
                r = self.session.get(url, headers=h, timeout=15)
                r.encoding = "utf-8"
                t = r.text or ""
                if r.status_code in (403, 503) or self._is_gate(t):
                    self._switch(); continue
                if r.status_code == 404:
                    return ""
                if r.status_code >= 400 or not t:
                    self._switch(); continue
                self.cache[url] = t
                return t
            except Exception:
                last = ""
                self._switch()
        return last
    def _switch(self):
        self.site_idx = (self.site_idx + 1) % len(self.sites)
        self.host = self.sites[self.site_idx]
    def _txt(self, s):
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(s or ""))).strip()
    def _videos(self, text):
        out, seen = [], set()
        for chunk in re.split(r"<div\s+class=['\"]post", text or "", flags=re.I)[1:]:
            card = chunk[:2600]
            m = (re.search(r"href=[\"'](?:https?:)?//[^\"']*?/zh/([A-Za-z0-9\-]+)_content/(\d+)/([^\"'/?#]+?)\.html", card, re.I)
                 or re.search(r"href=[\"']/?zh/([A-Za-z0-9\-]+)_content/(\d+)/([^\"'/?#]+?)\.html", card, re.I))
            if not m: continue
            vid = "%s_content/%s/%s" % (m.group(1), m.group(2), m.group(3))
            if vid in seen: continue
            tm = (re.search(r"<h3[^>]*>[\s\S]{0,200}?<a[^>]*>([\s\S]{1,400}?)</a>", card, re.I)
                  or re.search(r"<h3[^>]*>([\s\S]{1,400}?)</h3>", card, re.I))
            title = self._txt(tm.group(1)) if tm else ""
            if not title:
                am = re.search(r"<a[^>]+href=[\"'][^\"']*_content/[^\"']*[\"'][^>]*>([\s\S]{1,300}?)</a>", card, re.I)
                title = self._txt(am.group(1)) if am else m.group(3).replace("-", " ")
            pic = ""
            im = re.search(r"<img[^>]*>", card, re.I)
            if im:
                pm = re.search(r"(?:data-original|data-src|src)=['\"]([^'\"]+)['\"]", im.group(0), re.I)
                if pm: pic = self._abs(pm.group(1))
            if not pic:
                pm = re.search(r"poster=['\"]([^'\"]+)['\"]", card, re.I)
                if pm: pic = self._abs(pm.group(1))
            if ".invalid" in pic: pic = ""
            mm = re.search(r"<div class=['\"]meta['\"]>([^<]{1,40})</div>", card, re.I)
            seen.add(vid)
            out.append({"vod_id": vid, "vod_name": title, "vod_pic": pic,
                        "vod_remarks": self._txt(mm.group(1)) if mm else ""})
        return out
    def _list_url(self, cid, pg):
        return "/zh/%s_list/all/%d.html" % (cid, max(1, int(pg or 1)))
    def homeContent(self, filter):
        items = self._videos(self._get(self._list_url("chinese", 1)))
        return {"class": [{"type_id": c, "type_name": n} for c, n in CATS],
                "list": items, "filters": {}}
    def homeVideoContent(self):
        return {"list": self._videos(self._get(self._list_url("chinese", 1)))}
    def categoryContent(self, cid, pg, filter, ext):
        pg = int(pg or 1)
        cid = cid if any(c == cid for c, _ in CATS) else "chinese"
        items = self._videos(self._get(self._list_url(cid, pg)))
        return {"page": pg, "pagecount": 9999, "limit": 90, "total": 999999, "list": items}
    def _ld(self, text):
        m = re.search(r"<script type=\"application/ld\+json\">([\s\S]*?)</script>", text or "", re.I)
        if not m: return {}
        try: return json.loads(m.group(1)) or {}
        except Exception: return {}
    def _meta(self, text, field):
        m = re.search(r"<li class='posts-headline'>\s*" + field + r"\s*:?\s*</li>\s*<li class='posts-message'>([\s\S]{1,300}?)</li>", text or "", re.I)
        if m: return self._txt(m.group(1))
        m = re.search(field + r"\s*:([^<]{1,60})", text or "", re.I)
        return self._txt(m.group(1)) if m else ""
    def _consts(self, text):
        def grab(name):
            m = re.search(r"(?:var\s+)?\b" + name + r"\s*=\s*(['\"]?)([^'\";]{1,48})\1\s*;", text or "")
            return m.group(2).strip() if m else ""
        return {"key": grab("argdeqweqweqwe"), "iv": grab("hdddedg252"),
                "xor": int(grab("hadeedg252") or 0x12), "base": int(grab("hcdeedg252") or 2)}
    def _guess_enc(self, s):
        out = []
        for base in range(2, 31):
            if len(out) >= 6: break
            sep = chr(base + 97)
            if sep not in s: continue
            parts = s.split(sep)
            if len(parts) < 8: continue
            if any(not p or not re.match(r"^[0-9A-Za-z]+$", p) for p in parts): continue
            try:
                nums = [int(p, base) for p in parts]
            except Exception:
                continue
            for xor in range(256):
                chars = [n ^ xor for n in nums]
                if any(c < 0x20 or c > 0x7e for c in chars): continue
                text = "".join(chr(c) for c in chars)
                if len(text) % 4 or not re.match(r"^[A-Za-z0-9+/]+={0,2}$", text): continue
                out.append({"base": base, "xor": xor, "text": text})
                if len(out) >= 6: break
        return out
    def _mvarr(self, text):
        out, seen = [], set()
        def enc_of(body):
            for s in re.findall(r"'([^'\\]*)'|\"([^\"\\]*)\"", body):
                s = s[0] or s[1]
                if len(s) < 20 or not re.match(r"^[0-9A-Za-z]+$", s): continue
                if self._guess_enc(s): return s
            return ""
        for m in re.finditer(r"mvarr\[\s*(['\"]?)([\w.]+)\1\s*\]\s*=\s*\[([\s\S]*?)\]\s*;", text or ""):
            key, body = m.group(2), m.group(3)
            if key in seen: continue
            enc = enc_of(body)
            if not enc: continue
            rm = re.search(r"numresolution=(\d+)", body)
            res = int(rm.group(1)) if rm else (1080 if "1080" in key+body else 720 if "720" in key+body else 480 if "480" in key+body else 1080)
            seen.add(key)
            out.append({"key": key, "enc": enc, "res": res})
        for m in re.finditer(r"mvarr\[\s*(['\"]?)([\w.]+)\1\s*\]\s*=\s*\{([\s\S]*?)\}\s*;", text or ""):
            key, body = m.group(2), m.group(3)
            if key in seen: continue
            enc = enc_of(body)
            if not enc: continue
            seen.add(key)
            out.append({"key": key, "enc": enc, "res": 1080})
        out.sort(key=lambda x: -x["res"])
        return out
    def detailContent(self, ids):
        vid = str(ids[0]).strip("/").replace(".html", "")
        text = self._get("/zh/" + vid + ".html")
        ld = self._ld(text)
        name = self._txt(ld.get("name") or "")
        if not name:
            m = re.search(r"<h1[^>]*>([\s\S]{1,300}?)</h1>", text, re.I)
            name = self._txt(m.group(1)) if m else vid.split("/")[-1]
        pic = self._abs(ld.get("thumbnailUrl") or "")
        lines = self._mvarr(text)
        play_from, play_url = [], []
        for i, ln in enumerate(lines):
            play_from.append("线路%d · %dP" % (i + 1, ln["res"]))
            play_url.append("正片 %dP$%s|%s" % (ln["res"], ln["key"], vid))
        content = []
        if ld.get("description"): content.append(self._txt(ld["description"]))
        for label, field in [("發行商", "發行商"), ("製作商", "製作商"), ("導演", "導演")]:
            v = self._meta(text, field)
            if v and v != "未知": content.append(label + "：" + v)
        if ld.get("uploadDate"): content.append("更新：" + str(ld["uploadDate"])[:10])
        return {"list": [{"vod_id": vid, "vod_name": name, "vod_pic": pic,
                          "vod_remarks": self._meta(text, "番號"),
                          "vod_content": "\n".join(content),
                          "vod_play_from": "$$$".join(play_from) or "默认线路",
                          "vod_play_url": "$$$".join(play_url)}]}
    def searchContentPage(self, key, quick, pg):
        pg = int(pg or 1)
        kw = re.sub(r"[/\\?#%]", " ", str(key or "")).strip()
        items = []
        if kw:
            items = self._videos(self._get("/zh/fc_search/all/" + urllib.parse.quote(kw) + "/%d.html" % pg))
        return {"list": items, "page": pg, "pagecount": 9999, "limit": 90, "total": 999999}
    def searchContent(self, key, quick, pg="1"):
        return self.searchContentPage(key, quick, pg)
    def _decode_play_id(self, enc, consts):
        key = consts["key"].encode()[:16]
        iv = consts["iv"].encode()[:16]
        if len(key) != 16 or len(iv) != 16:
            return ""
        candidates = []
        base = consts["base"] if 2 <= consts["base"] <= 30 else 2
        sep = chr(base + 97)
        if sep in enc:
            try:
                nums = [int(p, base) for p in enc.split(sep)]
                chars = [n ^ consts["xor"] for n in nums]
                if all(0x20 <= c <= 0x7e for c in chars):
                    text = "".join(chr(c) for c in chars)
                    if len(text) % 4 == 0 and re.match(r"^[A-Za-z0-9+/]+={0,2}$", text):
                        candidates.append(text)
            except Exception:
                pass
        for g in self._guess_enc(enc):
            if g["text"] not in candidates:
                candidates.append(g["text"])
        for cand in candidates:
            try:
                plain = _aes_cbc_decrypt(base64.b64decode(cand), key, iv).decode("utf-8", "ignore")
            except Exception:
                continue
            plain = re.sub(r"[^A-Za-z0-9\-_.]", "", plain)
            if len(plain) >= 12:
                return plain
        return ""
    def playerContent(self, flag, id, vipFlags):
        raw = str(id or "")
        line_key, vid = "", raw
        if "|" in raw:
            line_key, vid = raw.split("|", 1)
        vid = vid.strip("/").replace(".html", "")
        detail_url = self.host + "/zh/" + vid + ".html"
        text = self._get("/zh/" + vid + ".html")
        consts = self._consts(text)
        lines = self._mvarr(text)
        header = {"User-Agent": self.ua, "Referer": self.host + "/"}
        if not lines:
            return {"parse": 1, "playUrl": "", "url": detail_url, "header": header}
        chosen = None
        for ln in lines:
            if line_key and ln["key"] == line_key:
                chosen = ln; break
        if not chosen:
            chosen = lines[0]
        play_id = self._decode_play_id(chosen["enc"], consts)
        if not play_id:
            return {"parse": 1, "playUrl": "", "url": detail_url, "header": header}
        play_path = "/js/player/play.php?numresolution=%d&id=%s" % (
            chosen["res"] or 1080, urllib.parse.quote(play_id, safe=""))
        body = self._get(play_path, referer=detail_url)
        sources = []
        for m in re.finditer(r"src:\s*'([^']+?\.(?:m3u8|mp4)[^']*)'\s*(?:,\s*type:\s*'[^']*'\s*)?(?:,\s*size:\s*(\d+))?", body or "", re.I):
            u = self._abs(m.group(1))
            if u not in sources:
                sources.append(u)
        if not sources:
            for m in re.finditer(r"(https?://[^'\"\s]+?\.m3u8[^'\"\s]*)", body or ""):
                if m.group(1) not in sources:
                    sources.append(m.group(1))
        if not sources:
            return {"parse": 1, "playUrl": "", "url": detail_url, "header": header}
        return {"parse": 0, "playUrl": "", "url": sources[0], "header": header}
