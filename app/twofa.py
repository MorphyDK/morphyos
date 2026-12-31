"""MorphyOS - two-factor login: a code from an app on your phone, besides the password.

The ordinary 6-digit codes of every authenticator app (RFC 6238). Nothing is sent anywhere: the QR code is drawn here.

  * A code works once. A backup code too, and those are only saved scrambled.
  * After ten wrong codes in 15 minutes no codes are accepted for a while, not even from the right phone.
  * A device you choose to trust skips the code for 30 days, but never the password.
"""
import base64
import hashlib
import hmac
import re
import secrets
import threading
import time
import urllib.parse

ABC = "abcdefghjkmnpqrstuvwxyz23456789"      # no 0/o and no 1/i/l
TRUST = 30 * 86400
_wrong, _lock = [], threading.Lock()


def code_at(secret, step):
    mac = hmac.new(base64.b32decode(secret), int(step).to_bytes(8, "big"), "sha1").digest()
    o = mac[-1] & 15
    return f"{(int.from_bytes(mac[o:o + 4], 'big') & 0x7FFFFFFF) % 1000000:06d}"


def match(secret, code, drift=1):
    """The half minute a code belongs to, or None. One step of slack either way for clocks that are a little off."""
    now, hit = int(time.time() // 30), None
    for d in range(-drift, drift + 1):
        if hmac.compare_digest(code_at(secret, now + d), code):
            hit = now + d
    return hit


def clean(code):
    return re.sub(r"[\s\-]", "", str(code or ""))[:20].lower()


def _scramble(code, salt):
    return hashlib.pbkdf2_hmac("sha256", code.encode(), bytes.fromhex(salt), 100_000).hex()


def new_codes():
    """(ten backup codes to show once, what is saved)"""
    codes, salt = ["".join(secrets.choice(ABC) for _ in range(10)) for _ in range(10)], secrets.token_hex(16)
    return [f"{c[:5]}-{c[5:]}" for c in codes], {"salt": salt, "codes": [_scramble(c, salt) for c in codes]}


def new_secret(name):
    secret, q = base64.b32encode(secrets.token_bytes(20)).decode(), urllib.parse.quote
    uri = f"otpauth://totp/MorphyOS:{q(name)}?secret={secret}&issuer=MorphyOS"
    return secret, {"secret": " ".join(secret[i:i + 4] for i in range(0, 32, 4)), "uri": uri, "qr": qr_rows(uri)}


def use(t, code):
    """Checks a code against the saved t and uses it up in there. "app", "backup" or None."""
    code = clean(code)
    if re.fullmatch(r"[0-9]{6}", code):
        step = match(t["secret"], code)
        if step is None or step <= int(t.get("last") or 0):              # wrong, or used before
            return None
        t["last"] = step
        return "app"
    if re.fullmatch(rf"[{ABC}]{{10}}", code):
        h, had = _scramble(code, t["salt"]), t.get("codes") or []
        left = [x for x in had if not hmac.compare_digest(x, h)]
        if len(left) < len(had):
            t["codes"] = left
            return "backup"
    return None


def may_try():
    """Counted before the code is checked, so that many at once can't slip through. False: wait. Else how many so far."""
    now = time.time()
    with _lock:
        _wrong[:] = [x for x in _wrong if now - x < 900]
        if len(_wrong) >= 10:
            return False
        _wrong.append(now)
        return len(_wrong)


def right():
    with _lock:
        _wrong.clear()


def trust(key):
    """A signed mark for a device you trust. Worth nothing without the password."""
    val = f"{int(time.time()) + TRUST}.{secrets.token_hex(8)}"
    return f"{val}.{hmac.new(bytes.fromhex(key), val.encode(), 'sha256').hexdigest()}"


def trusted(key, value):
    m = re.fullmatch(r"(([0-9]{10,11})\.[0-9a-f]{16})\.([0-9a-f]{64})", value or "")
    if not key or not m or int(m[2]) < time.time():
        return False
    return hmac.compare_digest(hmac.new(bytes.fromhex(key), m[1].encode(), "sha256").hexdigest(), m[3])


def mark_id(value):
    """The name of a mark, so that one device can lose its trust without the others."""
    p = str(value or "").split(".")
    return p[1] if len(p) == 3 else ""


# A small QR code maker (byte mode, error correction M, versions 1-10), so the secret never leaves MorphyOS.

_QR_M = {1: (10, [(1, 16)]), 2: (16, [(1, 28)]), 3: (26, [(1, 44)]), 4: (18, [(2, 32)]), 5: (24, [(2, 43)]),
         6: (16, [(4, 27)]), 7: (18, [(4, 31)]), 8: (22, [(2, 38), (2, 39)]), 9: (22, [(3, 36), (2, 37)]),
         10: (26, [(4, 43), (1, 44)])}                                            # version: ec per block, [(blocks, data)]
_QR_ALIGN = {1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34], 7: [6, 22, 38], 8: [6, 24, 42],
             9: [6, 26, 46], 10: [6, 28, 50]}


def _qr_mul(a, b):
    r = 0
    while b:
        if b & 1:
            r ^= a
        a = (a << 1) ^ (0x11D if a & 128 else 0)
        b >>= 1
    return r


def _qr_ec(data, n):
    gen, root = [1], 1
    for _ in range(n):
        gen = [x ^ _qr_mul(y, root) for x, y in zip(gen + [0], [0] + gen)]
        root = _qr_mul(root, 2)
    rem = [0] * n
    for d in data:
        f = d ^ rem.pop(0)
        rem.append(0)
        rem = [x ^ _qr_mul(g, f) for x, g in zip(rem, gen[1:])]
    return rem


def qr_rows(text):
    """The QR code as rows of "0"/"1" (without the white border)."""
    raw = text.encode()
    for ver, (ecn, groups) in _QR_M.items():
        cap, lenbits = sum(b * d for b, d in groups), 8 if ver < 10 else 16
        if 4 + lenbits + 8 * len(raw) <= cap * 8:
            break
    else:
        raise ValueError("Too long for a QR code")
    bits = "0100" + format(len(raw), f"0{lenbits}b") + "".join(format(b, "08b") for b in raw)
    bits += "0" * min(4, cap * 8 - len(bits))
    bits += "0" * (-len(bits) % 8)
    data = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    data += [(0xEC, 0x11)[i % 2] for i in range(cap - len(data))]
    blocks, k = [], 0
    for n, d in groups:
        for _ in range(n):
            blocks.append(data[k:k + d])
            k += d
    ecs = [_qr_ec(b, ecn) for b in blocks]
    words = [b[i] for i in range(max(map(len, blocks))) for b in blocks if i < len(b)] + [e[i] for i in range(ecn) for e in ecs]
    stream = "".join(format(w, "08b") for w in words)
    size = 17 + 4 * ver
    m, fixed = [[0] * size for _ in range(size)], [[False] * size for _ in range(size)]

    def put(r, c, v):
        if 0 <= r < size and 0 <= c < size:
            m[r][c], fixed[r][c] = int(v), True
    for r0, c0 in ((0, 0), (0, size - 7), (size - 7, 0)):                         # the three big corners
        for r in range(-1, 8):
            for c in range(-1, 8):
                put(r0 + r, c0 + c, max(abs(r - 3), abs(c - 3)) in (0, 1, 3))
    al = _QR_ALIGN[ver]
    for r0 in al:
        for c0 in al:
            if (r0, c0) not in ((6, 6), (6, size - 7), (size - 7, 6)):
                for r in range(-2, 3):
                    for c in range(-2, 3):
                        put(r0 + r, c0 + c, max(abs(r), abs(c)) != 1)
    for i in range(8, size - 8):
        put(6, i, i % 2 == 0)
        put(i, 6, i % 2 == 0)

    def fmt(mask):
        v = mask                                                                  # level M = 00
        rem = v << 10
        for i in range(4, -1, -1):
            if rem >> (i + 10) & 1:
                rem ^= 0x537 << i
        b = ((v << 10) | rem) ^ 0x5412
        bit = [b >> i & 1 for i in range(15)]
        for i in range(6):
            put(i, 8, bit[i])
        put(7, 8, bit[6])
        put(8, 8, bit[7])
        put(8, 7, bit[8])
        for i in range(9, 15):
            put(8, 14 - i, bit[i])
        for i in range(8):
            put(8, size - 1 - i, bit[i])
        for i in range(8, 15):
            put(size - 15 + i, 8, bit[i])
        put(size - 8, 8, 1)
    fmt(0)
    if ver >= 7:
        rem = ver << 12
        for i in range(5, -1, -1):
            if rem >> (i + 12) & 1:
                rem ^= 0x1F25 << i
        b = (ver << 12) | rem
        for i in range(18):
            put(i // 3, size - 11 + i % 3, b >> i & 1)
            put(size - 11 + i % 3, i // 3, b >> i & 1)
    pos, up, c = [], True, size - 1
    while c > 0:
        if c == 6:
            c -= 1
        for r in (range(size - 1, -1, -1) if up else range(size)):
            pos += [(r, x) for x in (c, c - 1) if not fixed[r][x]]
        up, c = not up, c - 2
    for (r, c), v in zip(pos, stream + "0" * 7):
        m[r][c] = int(v)
    rules = [lambda r, c: (r + c) % 2, lambda r, c: r % 2, lambda r, c: c % 3, lambda r, c: (r + c) % 3,
             lambda r, c: (r // 2 + c // 3) % 2, lambda r, c: r * c % 2 + r * c % 3,
             lambda r, c: (r * c % 2 + r * c % 3) % 2, lambda r, c: ((r + c) % 2 + r * c % 3) % 2]

    def score(g):
        s = 0
        for lines in (g, list(zip(*g))):
            for ln in lines:
                t = "".join(map(str, ln))
                s += sum(len(x) - 2 for x in re.findall(r"0{5,}|1{5,}", t))
                s += 40 * (len(re.findall(r"(?=00001011101|10111010000)", t)))
        s += 3 * sum(g[r][c] == g[r][c + 1] == g[r + 1][c] == g[r + 1][c + 1] for r in range(size - 1) for c in range(size - 1))
        return s + 10 * int(abs(sum(map(sum, g)) * 20 / size / size - 10))
    best, base = None, [row[:] for row in m]
    for i, rule in enumerate(rules):
        for r, c in pos:
            m[r][c] = base[r][c] ^ (rule(r, c) == 0)
        fmt(i)
        s = score(m)
        if best is None or s < best[0]:
            best = (s, ["".join(map(str, row)) for row in m])
    return best[1]
