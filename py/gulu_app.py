# GuluAPP Spider
import base64
import hashlib
import hmac
import json
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib

try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
        def getCache(self, key):
            return None

        def setCache(self, key, value):
            return "fail"

        def delCache(self, key):
            return "fail"


_API_URL = "http://103.45.132.22:19987/app/bn/v2"
_FAKE_UA = "Dalvik/2.1.0 (Linux; U; Android 11; Pixel 4)"


def _gf_mul8(a, b):
    r = 0
    for _ in range(8):
        if b & 1:
            r ^= a
        hi = a & 0x80
        a = (a << 1) & 0xFF
        if hi:
            a ^= 0x1B
        b >>= 1
    return r


def _build_sboxes():
    sbox = []
    for x in range(256):
        inv = 0
        if x:
            inv = 1
            base = x
            e = 254
            while e:
                if e & 1:
                    inv = _gf_mul8(inv, base)
                base = _gf_mul8(base, base)
                e >>= 1
        s = inv
        for r in (1, 2, 3, 4):
            s ^= ((inv << r) | (inv >> (8 - r))) & 0xFF
        sbox.append((s ^ 0x63) & 0xFF)
    inv_sbox = [0] * 256
    for i, v in enumerate(sbox):
        inv_sbox[v] = i
    return sbox, inv_sbox


_SBOX, _INV_SBOX = _build_sboxes()
_RCON = (0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1B, 0x36, 0x6C, 0xD8, 0xAB, 0x4D)
_MUL2 = [_gf_mul8(x, 2) for x in range(256)]
_MUL3 = [_gf_mul8(x, 3) for x in range(256)]
_MUL9 = [_gf_mul8(x, 9) for x in range(256)]
_MUL11 = [_gf_mul8(x, 11) for x in range(256)]
_MUL13 = [_gf_mul8(x, 13) for x in range(256)]
_MUL14 = [_gf_mul8(x, 14) for x in range(256)]


def _aes_expand_key(key):
    nk = len(key) // 4
    nr = nk + 6
    w = [list(key[4 * i:4 * i + 4]) for i in range(nk)]
    for i in range(nk, 4 * (nr + 1)):
        t = list(w[i - 1])
        if i % nk == 0:
            t = [_SBOX[t[1]] ^ _RCON[i // nk - 1], _SBOX[t[2]], _SBOX[t[3]], _SBOX[t[0]]]
        elif nk > 6 and i % nk == 4:
            t = [_SBOX[b] for b in t]
        w.append([w[i - nk][j] ^ t[j] for j in range(4)])
    round_keys = []
    for r in range(nr + 1):
        rk = []
        for c in range(4):
            rk.extend(w[4 * r + c])
        round_keys.append(rk)
    return round_keys, nr


def _shift_rows(s):
    out = [0] * 16
    for r in range(4):
        for c in range(4):
            out[r + 4 * c] = s[r + 4 * ((c + r) % 4)]
    return out


def _inv_shift_rows(s):
    out = [0] * 16
    for r in range(4):
        for c in range(4):
            out[r + 4 * c] = s[r + 4 * ((c - r) % 4)]
    return out


def _mix_columns(s):
    out = [0] * 16
    for c in range(4):
        a0 = s[4 * c]
        a1 = s[4 * c + 1]
        a2 = s[4 * c + 2]
        a3 = s[4 * c + 3]
        out[4 * c + 0] = _MUL2[a0] ^ _MUL3[a1] ^ a2 ^ a3
        out[4 * c + 1] = a0 ^ _MUL2[a1] ^ _MUL3[a2] ^ a3
        out[4 * c + 2] = a0 ^ a1 ^ _MUL2[a2] ^ _MUL3[a3]
        out[4 * c + 3] = _MUL3[a0] ^ a1 ^ a2 ^ _MUL2[a3]
    return out


def _inv_mix_columns(s):
    out = [0] * 16
    for c in range(4):
        a0 = s[4 * c]
        a1 = s[4 * c + 1]
        a2 = s[4 * c + 2]
        a3 = s[4 * c + 3]
        out[4 * c + 0] = _MUL14[a0] ^ _MUL11[a1] ^ _MUL13[a2] ^ _MUL9[a3]
        out[4 * c + 1] = _MUL9[a0] ^ _MUL14[a1] ^ _MUL11[a2] ^ _MUL13[a3]
        out[4 * c + 2] = _MUL13[a0] ^ _MUL9[a1] ^ _MUL14[a2] ^ _MUL11[a3]
        out[4 * c + 3] = _MUL11[a0] ^ _MUL13[a1] ^ _MUL9[a2] ^ _MUL14[a3]
    return out


class _AesCipher(object):
    def __init__(self, key):
        self.rks, self.nr = _aes_expand_key(key)

    def encrypt_block(self, block):
        rks = self.rks
        nr = self.nr
        s = [block[i] ^ rks[0][i] for i in range(16)]
        for rnd in range(1, nr):
            s = [_SBOX[b] for b in s]
            s = _shift_rows(s)
            s = _mix_columns(s)
            s = [s[i] ^ rks[rnd][i] for i in range(16)]
        s = [_SBOX[b] for b in s]
        s = _shift_rows(s)
        return bytes(s[i] ^ rks[nr][i] for i in range(16))

    def decrypt_block(self, block):
        rks = self.rks
        nr = self.nr
        s = [block[i] ^ rks[nr][i] for i in range(16)]
        for rnd in range(nr - 1, 0, -1):
            s = _inv_shift_rows(s)
            s = [_INV_SBOX[b] for b in s]
            s = [s[i] ^ rks[rnd][i] for i in range(16)]
            s = _inv_mix_columns(s)
        s = _inv_shift_rows(s)
        s = [_INV_SBOX[b] for b in s]
        return bytes(s[i] ^ rks[0][i] for i in range(16))


def _aes_cbc_encrypt(key, iv, data):
    pad = 16 - (len(data) % 16)
    data = data + bytes([pad]) * pad
    cipher = _AesCipher(key)
    out = bytearray()
    prev = iv
    for i in range(0, len(data), 16):
        blk = bytes(data[i + j] ^ prev[j] for j in range(16))
        enc = cipher.encrypt_block(blk)
        out.extend(enc)
        prev = enc
    return bytes(out)


def _aes_cbc_decrypt(key, iv, data):
    if not data or len(data) % 16:
        raise ValueError("bad cbc length")
    cipher = _AesCipher(key)
    out = bytearray()
    prev = iv
    for i in range(0, len(data), 16):
        blk = data[i:i + 16]
        dec = cipher.decrypt_block(blk)
        out.extend(dec[j] ^ prev[j] for j in range(16))
        prev = blk
    pad = out[-1]
    if pad < 1 or pad > 16 or bytes(out[-pad:]) != bytes([pad]) * pad:
        raise ValueError("bad pkcs7 padding")
    return bytes(out[:-pad])


_GHASH_R = 0xE1000000000000000000000000000000


def _gf_mul128(x, y):
    z = 0
    v = y
    for i in range(128):
        if (x >> (127 - i)) & 1:
            z ^= v
        if v & 1:
            v = (v >> 1) ^ _GHASH_R
        else:
            v >>= 1
    return z


def _ghash_tables(h_int):
    tbl = []
    for pos in range(32):
        shift = 4 * (31 - pos)
        tbl.append([_gf_mul128(n << shift, h_int) for n in range(16)])
    return tbl


def _ghash(tbl, data):
    y = 0
    for i in range(0, len(data), 16):
        blk = data[i:i + 16]
        if len(blk) < 16:
            blk = blk + b"\x00" * (16 - len(blk))
        y ^= int.from_bytes(blk, "big")
        z = 0
        for pos in range(32):
            z ^= tbl[pos][(y >> (4 * (31 - pos))) & 0xF]
        y = z
    return y


def _gcm_crypt(cipher, j0, data):
    out = bytearray()
    base = j0 - (j0 & 0xFFFFFFFF)
    low = j0 & 0xFFFFFFFF
    idx = 0
    for i in range(0, len(data), 16):
        idx += 1
        ctr = base | ((low + idx) & 0xFFFFFFFF)
        ks = cipher.encrypt_block(ctr.to_bytes(16, "big"))
        blk = data[i:i + 16]
        out.extend(blk[j] ^ ks[j] for j in range(len(blk)))
    return bytes(out)


def _aes_gcm_encrypt(key, nonce, data):
    cipher = _AesCipher(key)
    h_int = int.from_bytes(cipher.encrypt_block(b"\x00" * 16), "big")
    j0 = int.from_bytes(nonce + b"\x00\x00\x00\x01", "big")
    ct = _gcm_crypt(cipher, j0, data)
    len_blk = (0).to_bytes(8, "big") + (len(data) * 8).to_bytes(8, "big")
    s = _ghash(_ghash_tables(h_int), ct + b"\x00" * ((16 - len(ct) % 16) % 16) + len_blk)
    tag = (s ^ int.from_bytes(cipher.encrypt_block(j0.to_bytes(16, "big")), "big")).to_bytes(16, "big")
    return ct + tag


def _aes_gcm_decrypt(key, nonce, data):
    if len(data) < 16:
        raise ValueError("gcm data too short")
    ct = data[:-16]
    tag = data[-16:]
    cipher = _AesCipher(key)
    h_int = int.from_bytes(cipher.encrypt_block(b"\x00" * 16), "big")
    j0 = int.from_bytes(nonce + b"\x00\x00\x00\x01", "big")
    len_blk = (0).to_bytes(8, "big") + (len(ct) * 8).to_bytes(8, "big")
    s = _ghash(_ghash_tables(h_int), ct + b"\x00" * ((16 - len(ct) % 16) % 16) + len_blk)
    expect = (s ^ int.from_bytes(cipher.encrypt_block(j0.to_bytes(16, "big")), "big")).to_bytes(16, "big")
    if not hmac.compare_digest(expect, tag):
        raise ValueError("gcm tag mismatch")
    return _gcm_crypt(cipher, j0, ct)


_EC_P = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
_EC_A = _EC_P - 3
_EC_B = 0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B
_EC_GX = 0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296
_EC_GY = 0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5
_EC_N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
_EC_G = (_EC_GX, _EC_GY)


def _ec_add(p1, p2):
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    x1, y1 = p1
    x2, y2 = p2
    if x1 == x2:
        if (y1 + y2) % _EC_P == 0:
            return None
        lam = (3 * x1 * x1 + _EC_A) * pow(2 * y1, _EC_P - 2, _EC_P) % _EC_P
    else:
        lam = (y2 - y1) * pow(x2 - x1, _EC_P - 2, _EC_P) % _EC_P
    x3 = (lam * lam - x1 - x2) % _EC_P
    y3 = (lam * (x1 - x3) - y1) % _EC_P
    return (x3, y3)


def _ec_mul(k, point):
    r = None
    add = point
    while k:
        if k & 1:
            r = _ec_add(r, add)
        add = _ec_add(add, add)
        k >>= 1
    return r


def _ec_on_curve(pt):
    x, y = pt
    if not (0 <= x < _EC_P and 0 <= y < _EC_P):
        return False
    return (y * y - (x * x * x + _EC_A * x + _EC_B)) % _EC_P == 0


def _norm32(v):
    b = v.to_bytes((v.bit_length() + 7) // 8, "big") if v else b""
    if len(b) > 32:
        return b[-32:]
    if len(b) < 32:
        return b"\x00" * (32 - len(b)) + b
    return b


def _varint(v):
    out = bytearray()
    while True:
        b = v & 0x7F
        v >>= 7
        if v:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def _pb_wvar(num, v):
    return _varint((num << 3) | 0) + _varint(v)


def _pb_wbytes(num, b):
    return _varint((num << 3) | 2) + _varint(len(b)) + b


def _pb_wstr(num, s):
    return _pb_wbytes(num, s.encode("utf-8"))


def _read_varint(buf, i):
    v = 0
    s = 0
    while True:
        if i >= len(buf) or s > 63:
            raise ValueError("malformed varint")
        b = buf[i]
        i += 1
        v |= (b & 0x7F) << s
        if not (b & 0x80):
            return v, i
        s += 7


def _pb_decode(buf):
    fields = []
    i = 0
    n = len(buf)
    while i < n:
        try:
            t, i = _read_varint(buf, i)
            num, wire = t >> 3, t & 7
            if num == 0:
                break
            if wire == 0:
                v, i = _read_varint(buf, i)
                fields.append((num, wire, v))
            elif wire == 2:
                ln, i = _read_varint(buf, i)
                if ln < 0 or ln > n - i:
                    break
                fields.append((num, wire, buf[i:i + ln]))
                i += ln
            elif wire == 1:
                if i + 8 > n:
                    break
                fields.append((num, wire, buf[i:i + 8]))
                i += 8
            elif wire == 5:
                if i + 4 > n:
                    break
                fields.append((num, wire, buf[i:i + 4]))
                i += 4
            else:
                break
        except (ValueError, IndexError):
            break
    return fields


def _pb_str(field):
    wire = field[1]
    v = field[2]
    if wire == 2:
        return v.decode("utf-8", errors="replace")
    if wire == 0:
        return str(v)
    return ""


def _pb_bytes(field):
    if field[1] == 2:
        return field[2]
    return b""


def _pb_long(field):
    if field[1] == 0:
        return field[2]
    return 0


def format_remarks(brand="蝴蝶影视", meta=""):
    clean_meta = str(meta or "").strip()
    clean_meta = re.sub(r"[\r\n\t]+", " ", clean_meta).strip()
    if clean_meta:
        return "%s | %s" % (brand, clean_meta)
    return brand


_CLASSES = [
    ("movie", "电影"),
    ("tv", "电视剧"),
    ("variety", "综艺"),
    ("anime", "动漫"),
    ("short", "短剧"),
    ("doc", "纪录片"),
    ("cn", "大陆剧"),
    ("hk", "港剧"),
    ("tw", "台剧"),
    ("us", "美剧"),
    ("kr", "韩剧"),
    ("jp", "日剧"),
]

_CAT_IDS = {
    "movie": 8, "tv": 9, "variety": 10, "anime": 11, "short": 12, "doc": 6,
    "cn": 34, "hk": 41, "tw": 42, "us": 35, "kr": 36, "jp": 38,
    "th": 39, "uk": 37, "ru": 45,
}

_PREFIX_NAMES = {
    "CO4K_": "咖啡4K",
    "rose_": "咖啡4K",
    "NBY-": "蚂蚁",
    "qsvip-": "熊出没",
    "qingshan-": "熊出没",
    "JP-": "旋风金牌",
    "xfy-": "新咕噜4K",
}

_STATIC_TEMPLATES = {
    "咖啡4K": "https://co4k.1ljx.com:32010/api/?key=6db7285d-c228-4cee-918e-67a01ef7c3f8&url=",
    "蚂蚁": "https://api.nbyjson.top:7788/api/?key=8LJohkjTZHC2F9ct48&url=",
    "熊出没": "https://jf.hxx2023.cc/api?key=Uw5rZokFSAywqcLN&url=",
    "旋风金牌": "http://111.170.58.215:4470/api.php?id=",
    "咕噜金牌": "http://111.170.58.215:4470/api.php?id=",
    "新咕噜4K": "http://172.247.189.48:7788/dsxt/api.php?user=xt&key=969632c8da19b3ef8c56e5b51011d5e0&j=19227eae77225a30&url=",
    "咕噜4K": "http://172.247.189.48:7788/dsxt/api.php?user=xt&key=e1234a9df0358c6d78f20721a1b7b055&j=b8582063bca37121&url=",
}

_FLAG_NAMES = {
    "dyttm3u8": "电影天堂",
    "bfzym3u8": "暴风资源",
    "lzm3u8": "量子资源",
    "ffm3u8": "非凡资源",
    "qq": "腾讯视频",
    "qiyi": "爱奇艺",
    "youku": "优酷",
    "newxfyun": "咕噜4K",
    "xfyun": "咕噜4K二线",
    "CO4K": "咖啡4K超清",
    "jplink": "金牌极速",
    "rose": "玫瑰4K",
    "NBY": "蚂蚁资源",
    "qsvip": "旋风VIP",
    "qingshan": "青山资源",
}

_VIDEO_EXTS = (".m3u8", ".mp4", ".flv", ".avi", ".mkv", ".ts", ".mov", ".rmvb", ".webm")


def _java_urlencode(s):
    out = []
    for b in s.encode("utf-8"):
        c = chr(b)
        if (0x30 <= b <= 0x39) or (0x41 <= b <= 0x5A) or (0x61 <= b <= 0x7A) or c in ".-*_":
            out.append(c)
        elif b == 0x20:
            out.append("+")
        else:
            out.append("%%%02X" % b)
    return "".join(out)


def _m3u8_rewrite(url):
    if not url or ".m3u8" not in url:
        return url
    u = re.sub(r"/\d{3,4}k[bB]?/", "/2000k/", url)
    u = re.sub(r"index_\d+k", "index_2000k", u)
    u = re.sub(r"/720[pP]/", "/1080p/", u)
    return u


def _normalize_parse_token(token):
    s = token.replace(" ", "+")
    s = _java_urlencode(s)
    s = s.replace("%3A", ":")
    s = s.replace("%2C", ",")
    s = s.replace("%5F", "_")
    s = s.replace("%2D", "-")
    return s



def _http_post(url, data, headers, timeout=5):
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.read()


def _http_get(url, headers, timeout=5):
    req = urllib.request.Request(url, headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.read()


class _GuluSession(object):
    def __init__(self):
        self.client_id = secrets.token_hex(8)
        self.session_id = None
        self.session_key = None
        self.booted = False
        self.templates = {}

    def handshake(self):
        try:
            priv = secrets.randbelow(_EC_N - 1) + 1
            pub_pt = _ec_mul(priv, _EC_G)
            pub65 = b"\x04" + _norm32(pub_pt[0]) + _norm32(pub_pt[1])
            hs_pb = _pb_wbytes(1, pub65) + _pb_wstr(2, "1.0.0") + _pb_wbytes(
                3, _pb_wvar(1, 1) + _pb_wvar(2, 1) + _pb_wvar(3, 1))
            hs_key_hex = secrets.token_hex(16)
            key = hs_key_hex.encode("utf-8")
            iv = secrets.token_bytes(16)
            body = base64.b64encode(iv + _aes_cbc_encrypt(key, iv, zlib.compress(hs_pb, 5)))
            status, resp = _http_post(_API_URL, body, {
                "Content-Type": "application/x-protobuf",
                "User-Agent": _FAKE_UA,
                "X-Player-Page-Protection": "1",
                "X-Handshake-Key": hs_key_hex,
            })
            if status != 200:
                return False
            raw = base64.b64decode(resp.decode("utf-8", errors="replace").strip())
            plain = zlib.decompress(_aes_cbc_decrypt(key, raw[:16], raw[16:]))
            sess_id = ""
            srv_pub = None
            for f in _pb_decode(plain):
                if f[0] == 1:
                    sess_id = _pb_str(f)
                elif f[0] == 2:
                    srv_pub = _pb_bytes(f)
            if not sess_id or not srv_pub or len(srv_pub) < 65:
                return False
            sx = int.from_bytes(srv_pub[1:33], "big")
            sy = int.from_bytes(srv_pub[33:65], "big")
            if not _ec_on_curve((sx, sy)):
                return False
            shared_pt = _ec_mul(priv, (sx, sy))
            if shared_pt is None:
                return False
            shared = _norm32(shared_pt[0])
            tmp = hmac.new(sess_id.encode("utf-8"), shared, hashlib.sha256).digest()
            sess_key = hmac.new(tmp, b"v2-session\x01", hashlib.sha256).digest()[:32]
            self.session_key = sess_key
            self.session_id = sess_id
            return True
        except Exception:
            return False

    def boot(self):
        dev = (_pb_wstr(1, "咕噜咕噜") + _pb_wstr(2, "2.1.2") + _pb_wstr(3, "com.jymqfh.xee")
               + _pb_wstr(4, self.client_id) + _pb_wstr(5, "212"))
        fp = (_pb_wstr(1, self.client_id) + _pb_wvar(2, 0) + _pb_wstr(3, "11")
              + _pb_wstr(4, "Pixel 4")
              + _pb_wstr(5, "google/redfin/redfin:11/RQ3A.211001.001")
              + _pb_wstr(6, "google") + _pb_wstr(7, "redfin") + _pb_wvar(8, 0)
              + _pb_wstr(9, "unknown") + _pb_wstr(10, "unknown")
              + _pb_wvar(11, 0) + _pb_wvar(12, 30))
        payload = (_pb_wstr(1, "v1") + _pb_wstr(2, "Android 11") + _pb_wstr(3, "gulu")
                   + _pb_wbytes(4, dev) + _pb_wbytes(5, fp))
        resp = self.call_api(1, 0, payload)
        ok = resp is not None
        self.booted = ok
        if ok:
            self.templates = {}
            for f in _pb_decode(resp):
                if f[0] == 7 and f[1] == 2:
                    tpl_name = ""
                    tpl_url = ""
                    for f2 in _pb_decode(_pb_bytes(f)):
                        if f2[0] == 2 and f2[1] == 2:
                            tpl_name = _pb_str(f2)
                        elif f2[0] == 3 and f2[1] == 2:
                            tpl_url = _pb_str(f2)
                    if tpl_name and tpl_url:
                        self.templates[tpl_name] = tpl_url
        return ok

    def ensure(self):
        if self.booted:
            return
        if not self.handshake():
            return
        self.boot()

    def call_api(self, group, action, payload):
        result = self._call_api_once(group, action, payload)
        if result is not None:
            return result
        if not self.booted:
            return None
        self.booted = False
        self.session_id = None
        self.session_key = None
        if not self.handshake():
            return None
        if not self.boot():
            return None
        return self._call_api_once(group, action, payload)

    def _call_api_once(self, group, action, payload):
        if self.session_key is None:
            return None
        try:
            ts = int(time.time() * 1000)
            inner = (_pb_wvar(1, ts) + _pb_wvar(2, group) + _pb_wvar(3, action)
                     + _pb_wstr(4, self.client_id) + _pb_wbytes(5, b"")
                     + _pb_wbytes(6, payload) + _pb_wvar(7, ts))
            comp_obj = zlib.compressobj(6, zlib.DEFLATED, -15)
            comp = comp_obj.compress(inner) + comp_obj.flush()
            nonce = secrets.token_bytes(12)
            ct = _aes_gcm_encrypt(self.session_key, nonce, comp)
            outer = _pb_wvar(1, ts) + _pb_wbytes(2, nonce + ct)
            status, resp = _http_post(_API_URL, outer, {
                "Content-Type": "application/x-protobuf",
                "User-Agent": _FAKE_UA,
                "X-Player-Page-Protection": "1",
                "X-Session-Id": self.session_id or "",
            })
            if status != 200:
                return None
            blob = None
            for f in _pb_decode(resp):
                if f[0] == 2 and f[1] == 2:
                    blob = _pb_bytes(f)
                    break
            if blob is None or len(blob) < 28:
                return None
            dec = _aes_gcm_decrypt(self.session_key, blob[:12], blob[12:])
            inf = zlib.decompressobj(-15)
            plain = inf.decompress(dec)
            for f in _pb_decode(plain):
                if f[0] == 4 and f[1] == 2:
                    return _pb_bytes(f)
            return None
        except Exception:
            return None


class Spider(BaseSpider):
    def __init__(self):
        super(Spider, self).__init__()
        self.siteUrl = _API_URL
        self.siteName = "咕噜APP"
        self.brandActor = "🦋 TG群: @tvshare23"
        self.brandDirector = "🦋 蝴蝶影视"
        self._session = _GuluSession()

    def init(self, extend=""):
        self.extend = extend

    def destroy(self):
        pass

    def getName(self):
        return self.siteName

    def isVideoFormat(self, url):
        if not url:
            return False
        low = str(url).lower()
        for ext in _VIDEO_EXTS:
            if ext in low:
                return True
        return False

    def manualVideoCheck(self):
        return False

    def _clean_text(self, raw):
        t = str(raw or "")
        t = re.sub(r"[\r\n\t]+", " ", t)
        t = re.sub(r"\s+", " ", t)
        return t.strip()

    def _clean_episode_name(self, raw):
        t = str(raw or "").replace("$", "").replace("#", "")
        t = re.sub(r"[\r\n\t]+", " ", t)
        t = re.sub(r"\s+", " ", t).strip()
        return t

    def _brand_block(self):
        sep = ""
        for _i in range(28):
            sep += "━"
        lines = []
        lines.append("🦋 蝴蝶影视交流群: @tvshare23")
        lines.append("当前主站: " + self.siteUrl)
        lines.append(sep)
        return "\n".join(lines)

    def _page_num(self, pg):
        try:
            page = int(str(pg))
        except Exception:
            page = 1
        if page < 1:
            page = 1
        return page

    def _parse_record(self, buf):
        vod_id = ""
        year = ""
        name = ""
        pic = ""
        remarks = ""
        for f in _pb_decode(buf):
            if f[0] == 1 and f[1] == 0:
                vod_id = str(_pb_long(f))
            elif f[0] == 2 and f[1] == 0:
                year = str(_pb_long(f))
            elif f[0] == 3 and f[1] == 2:
                name = _pb_str(f)
            elif f[0] == 6 and f[1] == 2:
                pic = _pb_str(f)
            elif f[0] == 11 and f[1] == 2:
                remarks = _pb_str(f)
            elif f[0] == 9 and f[1] == 2 and not remarks:
                remarks = _pb_str(f)
        if not vod_id or not name:
            return None
        return {
            "vod_id": vod_id,
            "vod_name": self._clean_text(name),
            "vod_pic": pic.strip(),
            "vod_remarks": remarks,
            "vod_year": year,
        }

    def _parse_list(self, buf, cap):
        items = []
        if not buf:
            return items
        for f in _pb_decode(buf):
            if f[1] != 2:
                continue
            entry = _pb_bytes(f)
            if len(entry) < 30:
                continue
            inner = _pb_decode(entry)
            got66 = False
            for f2 in inner:
                if f2[0] == 66 and f2[1] == 2:
                    rec = self._parse_record(_pb_bytes(f2))
                    if rec:
                        items.append(rec)
                    got66 = True
            if got66:
                continue
            if any(f2[0] == 2 and f2[1] == 0 for f2 in inner):
                rec = self._parse_record(entry)
                if rec:
                    items.append(rec)
            else:
                for f2 in inner:
                    if f2[0] == 3 and f2[1] == 2 and len(_pb_bytes(f2)) > 30:
                        rec = self._parse_record(_pb_bytes(f2))
                        if rec:
                            items.append(rec)
            if len(items) >= cap:
                break
        return items[:cap]

    def _card(self, rec):
        card = {
            "vod_id": rec["vod_id"],
            "vod_name": rec["vod_name"],
            "vod_pic": rec["vod_pic"],
            "vod_remarks": format_remarks("蝴蝶影视", rec["vod_remarks"]),
            "style": {"type": "rect", "ratio": 0.67},
        }
        if rec["vod_year"] and rec["vod_year"] != "0":
            card["vod_year"] = rec["vod_year"]
        return card

    def _cards(self, records):
        return [self._card(r) for r in records]

    def _filters(self):
        year_values = [{"n": "全部", "v": ""}]
        for y in range(2026, 2009, -1):
            year_values.append({"n": str(y), "v": str(y)})
        year_values.append({"n": "更早", "v": "2009"})
        sort_values = [
            {"n": "最热", "v": "vod_hits_week"},
            {"n": "最新", "v": "vod_time"},
            {"n": "评分", "v": "vod_score"},
        ]
        filters = {}
        for tid, _tname in _CLASSES:
            filters[tid] = [
                {"key": "year", "name": "年份", "init": "", "value": [dict(v) for v in year_values]},
                {"key": "sort", "name": "排序", "init": "vod_hits_week", "value": [dict(v) for v in sort_values]},
            ]
        return filters

    def homeContent(self, filter):
        classes = []
        for tid, tname in _CLASSES:
            classes.append({"type_id": tid, "type_name": tname})
        return {"class": classes, "filters": self._filters()}

    def homeVideoContent(self):
        self._session.ensure()
        resp = self._session.call_api(3, 66, _pb_wvar(1, 9) + _pb_wvar(2, 1))
        return {"list": self._cards(self._parse_list(resp, 24))}

    def categoryContent(self, tid, pg, filter, extend):
        page = self._page_num(pg)
        cat_id = _CAT_IDS.get(str(tid), 9)
        payload = _pb_wvar(1, cat_id) + _pb_wvar(2, page)
        ext = extend if isinstance(extend, dict) else {}
        year = str(ext.get("year") or "")
        sort = str(ext.get("sort") or "")
        if year:
            payload += _pb_wstr(3, year)
        if sort:
            payload += _pb_wbytes(5, _pb_wvar(1, 1) + _pb_wvar(2, 0) + _pb_wstr(3, sort))
        self._session.ensure()
        resp = self._session.call_api(3, 66, payload)
        records = self._parse_list(resp, 100)
        if 8 <= cat_id <= 12:
            threshold = 10
        elif cat_id == 6:
            threshold = 3
        else:
            threshold = 2
        has_more = len(records) >= threshold
        return {
            "list": self._cards(records),
            "page": page,
            "pagecount": page + 1 if has_more else page,
            "limit": max(len(records), 12),
            "total": len(records),
        }

    def detailContent(self, ids):
        raw = ids[0] if isinstance(ids, (list, tuple)) else ids
        raw_id = str(raw)
        try:
            num_id = int(raw_id)
        except Exception:
            return {"list": [], "msg": "Invalid ID"}
        self._session.ensure()
        payload = _pb_wvar(1, num_id) + _pb_wstr(4, "APP_PLATFORM_ANDROID_TV") + _pb_wvar(5, 0)
        resp = None
        for attempt in range(3):
            resp = self._session.call_api(3, 62, payload)
            if resp:
                break
            if attempt < 2:
                time.sleep(0.5 * (2 ** attempt))
        if not resp:
            return {"list": []}
        name = ""
        area = ""
        year = ""
        pic = ""
        content_text = ""
        remarks = ""
        types = []
        actors = []
        directors = []
        groups = []
        for f in _pb_decode(resp):
            num = f[0]
            wire = f[1]
            if wire == 0:
                continue
            if num == 5:
                name = _pb_str(f)
            elif num == 28:
                area = _pb_str(f)
            elif num == 30:
                year = _pb_str(f)
            elif num == 12:
                types.append(_pb_str(f))
            elif num == 13:
                pic = _pb_str(f)
            elif num == 17:
                actors.append(_pb_str(f))
            elif num == 18:
                directors.append(_pb_str(f))
            elif num == 21:
                content_text = _pb_str(f)
            elif num == 22:
                remarks = _pb_str(f)
            elif num == 75 and wire == 2:
                flag = ""
                eps = []
                for f2 in _pb_decode(_pb_bytes(f)):
                    if f2[0] == 1 and f2[1] == 2:
                        flag = _pb_str(f2)
                    elif f2[0] == 2 and f2[1] == 2 and len(_pb_bytes(f2)) > 10:
                        seq = ""
                        token = ""
                        ep_name = ""
                        for f3 in _pb_decode(_pb_bytes(f2)):
                            if f3[0] == 1 and f3[1] == 0:
                                seq = str(_pb_long(f3))
                            elif f3[0] == 3 and f3[1] == 2:
                                token = _pb_str(f3)
                            elif f3[0] == 4 and f3[1] == 2:
                                ep_name = _pb_str(f3)
                        if token:
                            if not ep_name:
                                ep_name = "第" + seq + "集"
                            eps.append((ep_name, token))
                if eps:
                    groups.append((flag, eps))
        name = self._clean_text(name) or raw_id
        type_name = "/".join(types[:4])
        play_from = []
        play_url = []
        used_names = set()
        for flag, eps in groups:
            kept = []
            for ep_name, token in eps:
                if token.startswith("http") or self._match_prefix(token) is not None:
                    clean = self._clean_episode_name(ep_name)
                    if not clean:
                        clean = ep_name
                    kept.append(clean + "$" + token)
            if not kept:
                continue
            display = _FLAG_NAMES.get(flag, flag)
            if display in used_names:
                display = display + "2"
            used_names.add(display)
            play_from.append(display)
            play_url.append("#".join(kept))
        poster = pic.strip()
        actor_text = self.brandActor
        if actors:
            actor_text = "、".join(actors[:12]) + " " + self.brandActor
        body = content_text.strip()
        if body:
            content = self._brand_block() + "\n" + body
        else:
            lines = [self._brand_block()]
            lines.append("标题: " + name)
            lines.append("分类: " + (type_name if type_name else "未知"))
            if play_from:
                lines.append("片源: " + " / ".join(play_from))
            lines.append("编号: " + raw_id)
            content = "\n".join(lines)
        vod = {
            "vod_id": raw_id,
            "vod_name": name,
            "vod_pic": poster,
            "vod_bg": poster,
            "vod_background": poster,
            "vod_banner": poster,
        }
        if type_name:
            vod["type_name"] = type_name
        if year:
            vod["vod_year"] = year
        if area:
            vod["vod_area"] = self._clean_text(area)
        vod["vod_actor"] = actor_text
        vod["vod_director"] = self.brandDirector
        vod["vod_remarks"] = format_remarks("蝴蝶影视", remarks)
        vod["vod_content"] = content
        vod["vod_play_from"] = "$$$".join(play_from)
        vod["vod_play_url"] = "$$$".join(play_url)
        return {"list": [vod]}

    def _match_prefix(self, token):
        for prefix in _PREFIX_NAMES:
            if token.startswith(prefix):
                return prefix
        return None

    def playerContent(self, flag, id, vipFlags=None):
        token = str(id or "")
        if not token:
            return {"list": [], "msg": "Empty ID", "parse": 0, "jx": 0}
        header = {"User-Agent": _FAKE_UA}
        if token.startswith("http"):
            parse = 0 if (".m3u8" in token or "m.php" in token) else 1
            return {"parse": parse, "jx": 0, "url": _m3u8_rewrite(token), "header": header}
        working = token
        if (working.startswith("CO4K_") or working.startswith("rose_")) and "+" in working and "%2B" not in working:
            working = _normalize_parse_token(working)
        prefix = self._match_prefix(working)
        if prefix is None:
            return {"list": [], "msg": "Unknown Prefix", "parse": 0, "jx": 0}
        vendor = _PREFIX_NAMES[prefix]
        self._session.ensure()
        if vendor in self._session.templates:
            template = self._session.templates[vendor]
        else:
            template = _STATIC_TEMPLATES.get(vendor)
        if not template:
            return {"list": [], "msg": "Missing API Template", "parse": 0, "jx": 0}
        target = template + _java_urlencode(working)
        vendor_msg = ""
        for attempt in range(2):
            try:
                status, resp = _http_get(target, {"User-Agent": _FAKE_UA})
                if status == 200:
                    text = resp.decode("utf-8", errors="replace")
                    play_url = ""
                    obj = None
                    try:
                        obj = json.loads(text)
                    except Exception:
                        obj = None
                    if isinstance(obj, dict):
                        code = obj.get("code")
                        if code is not None and str(code) != "200":
                            msg = str(obj.get("message") or obj.get("msg") or "").strip()
                            if msg:
                                vendor_msg = msg
                        else:
                            play_url = str(obj.get("url") or "").strip()
                    elif obj is None:
                        m = re.search(r'"url"\s*:\s*"([^"]+)"', text)
                        if m:
                            play_url = m.group(1)
                    if play_url:
                        play_url = play_url.replace("\\/", "/")
                        return {"parse": 0, "jx": 0, "url": _m3u8_rewrite(play_url), "header": header}
            except Exception:
                pass
            if attempt < 1:
                time.sleep(0.6)
        if vendor_msg:
            return {"list": [], "msg": vendor_msg, "parse": 0, "jx": 0}
        return {"list": [], "msg": "Parse Failed", "parse": 0, "jx": 0}

    def searchContent(self, key, quick, pg="1"):
        page = self._page_num(pg)
        payload = (_pb_wstr(1, str(key)) + _pb_wvar(2, page)
                   + _pb_wbytes(5, _pb_wvar(1, 1) + _pb_wvar(2, 0) + _pb_wstr(3, "vod_hits_week")))
        self._session.ensure()
        resp = None
        for attempt in range(3):
            resp = self._session.call_api(3, 61, payload)
            if resp is not None and len(resp) > 200:
                break
            if attempt < 2:
                time.sleep(0.5 * (2 ** attempt))
        if resp is None or len(resp) < 200:
            return {"list": []}
        records = self._parse_list(resp, 100)
        has_more = len(records) >= 10
        return {
            "list": self._cards(records),
            "page": page,
            "pagecount": page + 1 if has_more else page,
            "limit": max(len(records), 12),
            "total": len(records),
        }

    def liveContent(self, url):
        return ""
