"""Vertical glyph bounds from a CFF or CFF2 table (.otf fonts with PostScript outlines), standard library only.

Runs each glyph's Type 2 charstring (CFF spec, Adobe TN 5176/5177; CFF2 in the OpenType spec) and returns the exact
top and bottom of the outline, curve extremes included. Hints are skipped; they don't move the outline.
Variable (CFF2) fonts are read at their default instance, which is what Unreal renders: blends keep the
default values and drop the deltas.
"""
from __future__ import annotations

import math
import struct


def _index(data: bytes, pos: int, cff2: bool = False) -> tuple[list[bytes], int]:
    """A CFF INDEX at pos: (items, position after it). CFF2 counts are 4 bytes, CFF counts 2."""
    cw = 4 if cff2 else 2
    count = int.from_bytes(data[pos:pos + cw], "big")
    if count == 0:
        return [], pos + cw
    off_size = data[pos + cw]
    first = pos + cw + 1
    offs = [int.from_bytes(data[first + i * off_size: first + (i + 1) * off_size], "big") for i in range(count + 1)]
    base = first + (count + 1) * off_size - 1  # offsets count from the byte before the data
    return [data[base + offs[i]: base + offs[i + 1]] for i in range(count)], base + offs[-1]


def _real(b: bytes, i: int) -> tuple[float, int]:
    s = ""
    while True:
        byte = b[i]
        i += 1
        for nib in (byte >> 4, byte & 0xF):
            if nib == 0xF:
                return float(s or 0), i
            s += "0123456789.EE?-"[nib] + ("-" if nib == 0xC else "")


def _dict(b: bytes, regions: list[int] | None = None) -> dict[int, list[float]]:
    """A Top or Private DICT. Two-byte operators are keyed 1200 + second byte.
    regions: deltas per blended value for each vsindex (CFF2 only); blend (23) keeps the default values."""
    out, args, i, vsindex = {}, [], 0, 0
    while i < len(b):
        b0 = b[i]
        if b0 == 23:                                       # CFF2 blend: n defaults, n*k deltas, n
            n = int(args.pop())
            k = (regions or [0])[vsindex]
            if n * k:
                del args[len(args) - n * k:]
            i += 1
        elif b0 <= 27:
            op = 1200 + b[i + 1] if b0 == 12 else b0
            i += 2 if b0 == 12 else 1
            if op == 22:                                   # CFF2 vsindex
                vsindex = int(args[0])
            out[op], args = args, []
        elif b0 == 28:
            args.append(struct.unpack_from(">h", b, i + 1)[0]); i += 3
        elif b0 == 29:
            args.append(struct.unpack_from(">i", b, i + 1)[0]); i += 5
        elif b0 == 30:
            v, i = _real(b, i + 1); args.append(v)
        elif 32 <= b0 <= 246:
            args.append(b0 - 139); i += 1
        elif 247 <= b0 <= 250:
            args.append((b0 - 247) * 256 + b[i + 1] + 108); i += 2
        elif 251 <= b0 <= 254:
            args.append(-(b0 - 251) * 256 - b[i + 1] - 108); i += 2
        else:
            raise ValueError(f"bad DICT byte {b0}")
    return out


def _bias(subrs: list) -> int:
    n = len(subrs)
    return 107 if n < 1240 else 1131 if n < 33900 else 32768


# CFF Standard Encoding as SIDs (CFF spec appendix B), for accented glyphs built with endchar 'seac'.
_STD_ENC = [0] * 32 + list(range(1, 96)) + [0] * 34 + list(range(96, 111)) + [0] + list(range(111, 115)) + [0] + \
    list(range(115, 123)) + [0] + [123] + [0] + list(range(124, 132)) + [0] + [132, 133] + [0] + list(range(134, 138)) + \
    [0] * 16 + [138] + [0] + [139] + [0] * 4 + list(range(140, 144)) + [0] * 5 + [144] + [0] * 3 + [145] + [0] * 2 + \
    list(range(146, 150)) + [0] * 4


class _Font:
    def __init__(self, data: bytes, off: int):
        d = data[off:]
        self.d = d
        self.cff2 = d[0] == 2
        hdr_size = d[2]
        if self.cff2:                                      # header, Top DICT (not an INDEX), Global Subr INDEX
            top_len, = struct.unpack_from(">H", d, 3)
            top = _dict(d[hdr_size:hdr_size + top_len])
            self.gsubrs, _ = _index(d, hdr_size + top_len, True)
            self.regions = self._regions(int(top[24][0])) if 24 in top else [0]
        else:
            _, pos = _index(d, hdr_size)                   # Name INDEX
            tops, pos = _index(d, pos)                     # Top DICT INDEX
            _, pos = _index(d, pos)                        # String INDEX
            self.gsubrs, _ = _index(d, pos)                # Global Subr INDEX
            top = _dict(tops[0])
            self.regions = [0]
        self.charstrings, _ = _index(d, int(top[17][0]), self.cff2)

        def private(dct):
            """(local subrs, default vsindex) of a Font DICT's Private DICT."""
            if 18 not in dct:
                return [], 0
            size, p = int(dct[18][0]), int(dct[18][1])
            pd = _dict(d[p:p + size], self.regions)
            subrs = _index(d, p + int(pd[19][0]), self.cff2)[0] if 19 in pd else []
            return subrs, int(pd[22][0]) if 22 in pd else 0

        if 1236 in top:                                    # FDArray: CID-keyed CFF, and every CFF2 font
            fds, _ = _index(d, int(top[1236][0]), self.cff2)
            self.fd_private = [private(_dict(f, self.regions)) for f in fds]
            self.fd_select = self._fd_select(int(top[1237][0])) if 1237 in top else None
            self.charset = None
        else:
            self.fd_private = [private(top)]
            self.fd_select = None
            self.charset = self._charset(int(top.get(15, [0])[0]))

    def _regions(self, p: int) -> list[int]:
        """Regions per ItemVariationData (indexed by vsindex): how many deltas follow each blended value."""
        d, ivs = self.d, p + 2                             # a uint16 length precedes the ItemVariationStore
        count, = struct.unpack_from(">H", d, ivs + 6)
        out = []
        for j in range(count):
            o, = struct.unpack_from(">I", d, ivs + 8 + 4 * j)
            out.append(struct.unpack_from(">H", d, ivs + o + 4)[0])
        return out or [0]

    def _fd_select(self, p: int) -> list[int]:
        d, n = self.d, len(self.charstrings)
        fmt = d[p]
        if fmt == 0:
            return list(d[p + 1: p + 1 + n])
        if fmt == 3:
            nr, = struct.unpack_from(">H", d, p + 1)
            out = [0] * n
            for r in range(nr):
                first, fd = struct.unpack_from(">HB", d, p + 3 + 3 * r)
                nxt, = struct.unpack_from(">H", d, p + 3 + 3 * (r + 1))
                out[first:nxt] = [fd] * (nxt - first)
            return out
        if fmt == 4:                                       # CFF2: 32-bit glyph ids, 16-bit FD indexes
            nr, = struct.unpack_from(">I", d, p + 1)
            out = [0] * n
            for r in range(nr):
                first, fd = struct.unpack_from(">IH", d, p + 5 + 6 * r)
                nxt, = struct.unpack_from(">I", d, p + 5 + 6 * (r + 1))
                out[first:nxt] = [fd] * (nxt - first)
            return out
        raise ValueError(f"FDSelect format {fmt} not supported")

    def _charset(self, p: int) -> dict[int, int] | None:
        """SID -> glyph id, needed only to resolve 'seac' accents. None for the predefined charsets."""
        if p <= 2:
            return None
        d, n = self.d, len(self.charstrings)
        sids, fmt, q = [0], d[p], p + 1
        if fmt == 0:
            sids += list(struct.unpack_from(f">{n - 1}H", d, q))
        else:
            while len(sids) < n:
                first, = struct.unpack_from(">H", d, q)
                left = struct.unpack_from(">H" if fmt == 2 else ">B", d, q + 2)[0]
                sids += range(first, first + left + 1)
                q += 4 if fmt == 2 else 3
        return {sid: g for g, sid in enumerate(sids[:n])}

    def y_bounds(self, gid: int) -> tuple[float, float] | None:
        """(yMin, yMax) of the glyph's outline in font units; None if it has no outline (a space)."""
        b = _Bounds()
        self._run(gid, b, 0.0, 0.0)
        return (b.lo, b.hi) if b.hi is not None else None

    def _run(self, gid, b, dx, dy):
        lsubrs, vsindex = self.fd_private[self.fd_select[gid] if self.fd_select else 0]
        st = _State(b, dx, dy, self.cff2)
        st.k = self.regions[vsindex]
        seac = self._exec(self.charstrings[gid], st, lsubrs)
        if seac:
            adx, ady, bchar, achar = seac
            for code, ox, oy in ((bchar, 0, 0), (achar, adx, ady)):
                sid = _STD_ENC[int(code)]
                g = self.charset.get(sid) if self.charset else None
                if g is None:
                    raise ValueError(f"seac component code {code} not found in the font")
                self._run(g, b, dx + ox, dy + oy)

    def _exec(self, cs: bytes, s: "_State", lsubrs, depth=0):
        if depth > 10:
            raise ValueError("charstring subroutines nest too deep")
        a, i = s.stack, 0
        while i < len(cs):
            b0 = cs[i]
            if b0 >= 32 or b0 == 28 or b0 == 255:
                if b0 == 28:
                    a.append(struct.unpack_from(">h", cs, i + 1)[0]); i += 3
                elif b0 == 255:
                    a.append(struct.unpack_from(">i", cs, i + 1)[0] / 65536); i += 5
                elif b0 <= 246:
                    a.append(b0 - 139); i += 1
                elif b0 <= 250:
                    a.append((b0 - 247) * 256 + cs[i + 1] + 108); i += 2
                else:
                    a.append(-(b0 - 251) * 256 - cs[i + 1] - 108); i += 2
                continue
            i += 1
            if b0 in (1, 3, 18, 23):                       # stems
                s.width(len(a) % 2)
                s.stems += len(a) // 2
                a.clear()
            elif b0 in (19, 20):                           # hintmask / cntrmask: implicit vstems, then mask bytes
                s.width(len(a) % 2)
                s.stems += len(a) // 2
                a.clear()
                i += (s.stems + 7) // 8
            elif b0 == 21:
                s.width(len(a) > 2); s.move(a[-2], a[-1]); a.clear()
            elif b0 == 22:
                s.width(len(a) > 1); s.move(a[-1], 0); a.clear()
            elif b0 == 4:
                s.width(len(a) > 1); s.move(0, a[-1]); a.clear()
            elif b0 == 5:
                for k in range(0, len(a), 2):
                    s.line(a[k], a[k + 1])
                a.clear()
            elif b0 in (6, 7):                             # alternating h/v lines
                horiz = b0 == 6
                for v in a:
                    s.line(v, 0) if horiz else s.line(0, v)
                    horiz = not horiz
                a.clear()
            elif b0 == 8:
                for k in range(0, len(a), 6):
                    s.curve(*a[k:k + 6])
                a.clear()
            elif b0 == 24:                                 # rcurveline
                for k in range(0, len(a) - 2, 6):
                    s.curve(*a[k:k + 6])
                s.line(a[-2], a[-1]); a.clear()
            elif b0 == 25:                                 # rlinecurve
                for k in range(0, len(a) - 6, 2):
                    s.line(a[k], a[k + 1])
                s.curve(*a[-6:]); a.clear()
            elif b0 == 26:                                 # vvcurveto
                k, d1 = 0, 0
                if len(a) % 4:
                    d1, k = a[0], 1
                while k < len(a):
                    s.curve(d1, a[k], a[k + 1], a[k + 2], 0, a[k + 3]); d1 = 0; k += 4
                a.clear()
            elif b0 == 27:                                 # hhcurveto
                k, d1 = 0, 0
                if len(a) % 4:
                    d1, k = a[0], 1
                while k < len(a):
                    s.curve(a[k], d1, a[k + 1], a[k + 2], a[k + 3], 0); d1 = 0; k += 4
                a.clear()
            elif b0 in (30, 31):                           # vhcurveto / hvcurveto, alternating
                horiz, k, n = b0 == 31, 0, len(a)
                while k + 4 <= n:
                    last = n - k in (4, 5)
                    extra = a[k + 4] if last and n - k == 5 else 0
                    if horiz:
                        s.curve(a[k], 0, a[k + 1], a[k + 2], extra, a[k + 3])
                    else:
                        s.curve(0, a[k], a[k + 1], a[k + 2], a[k + 3], extra)
                    horiz = not horiz
                    k += 4
                a.clear()
            elif b0 in (10, 29):                           # callsubr / callgsubr
                subrs = lsubrs if b0 == 10 else self.gsubrs
                n = int(a.pop()) + _bias(subrs)
                r = self._exec(subrs[n], s, lsubrs, depth + 1)
                if r is not None:
                    return r
                if s.done:
                    return None
            elif b0 == 11:                                 # return
                return None
            elif b0 == 15 and self.cff2:                   # vsindex
                s.k = self.regions[int(a.pop())]
            elif b0 == 16 and self.cff2:                   # blend: keep the n defaults, drop n*k deltas
                n = int(a.pop())
                if n * s.k:
                    del a[len(a) - n * s.k:]
            elif b0 == 14:                                 # endchar; 4 extra args = 'seac' accented glyph
                s.width(len(a) in (1, 5))
                s.done = True
                return tuple(a[-4:]) if len(a) >= 4 else None
            elif b0 == 12:
                op = cs[i]; i += 1
                if op == 35:                               # flex
                    s.curve(*a[0:6]); s.curve(*a[6:12])
                elif op == 34:                             # hflex
                    s.curve(a[0], 0, a[1], a[2], a[3], 0); s.curve(a[4], 0, a[5], -a[2], a[6], 0)
                elif op == 36:                             # hflex1
                    s.curve(a[0], a[1], a[2], a[3], a[4], 0)
                    s.curve(a[5], 0, a[6], a[7], a[8], -(a[1] + a[3] + a[7]))
                elif op == 37:                             # flex1
                    dx = sum(a[0:10:2]); dy = sum(a[1:10:2])
                    s.curve(*a[0:6])
                    if abs(dx) > abs(dy):
                        s.curve(a[6], a[7], a[8], a[9], a[10], -dy)
                    else:
                        s.curve(a[6], a[7], a[8], a[9], -dx, a[10])
                else:
                    raise ValueError(f"charstring operator 12 {op} not supported")
                a.clear()
            else:
                raise ValueError(f"charstring operator {b0} not supported")
        return None


class _Bounds:
    def __init__(self):
        self.lo = self.hi = None

    def add(self, y):
        self.lo = y if self.lo is None else min(self.lo, y)
        self.hi = y if self.hi is None else max(self.hi, y)


class _State:
    def __init__(self, bounds, dx, dy, cff2=False):
        self.b, self.x, self.y = bounds, dx, dy
        self.stack, self.stems, self.done, self.k = [], 0, False, 0
        self._width_seen = cff2                            # CFF2 charstrings carry no width

    def width(self, present):
        # The advance width, if given, comes first on the first stack-clearing operator; drop it.
        if not self._width_seen and present:
            self.stack.pop(0)
        self._width_seen = True

    def move(self, dx, dy):
        self.x += dx; self.y += dy

    def line(self, dx, dy):
        self.b.add(self.y); self.x += dx; self.y += dy; self.b.add(self.y)

    def curve(self, dxa, dya, dxb, dyb, dxc, dyc):
        y0 = self.y
        y1 = y0 + dya; y2 = y1 + dyb; y3 = y2 + dyc
        self.x += dxa + dxb + dxc; self.y = y3
        self.b.add(y0); self.b.add(y3)
        # Interior extremes: roots of the derivative of the cubic's y, for t in (0, 1).
        a = -y0 + 3 * y1 - 3 * y2 + y3
        bq = 2 * (y0 - 2 * y1 + y2)
        c = y1 - y0
        roots = []
        if abs(a) < 1e-9:
            if abs(bq) > 1e-9:
                roots = [-c / bq]
        else:
            disc = bq * bq - 4 * a * c
            if disc >= 0:
                r = math.sqrt(disc)
                roots = [(-bq + r) / (2 * a), (-bq - r) / (2 * a)]
        for t in roots:
            if 0 < t < 1:
                mt = 1 - t
                self.b.add(mt ** 3 * y0 + 3 * mt * mt * t * y1 + 3 * mt * t * t * y2 + t ** 3 * y3)


def glyph_y(data: bytes, cff_offset: int, cmap: dict[int, int]) -> dict[int, tuple[int, int]]:
    """codepoint -> (yMin, yMax) in font units, rounded outward."""
    font = _Font(data, cff_offset)
    out, cache = {}, {}
    for cp, gid in cmap.items():
        if gid >= len(font.charstrings):
            continue
        if gid not in cache:
            yb = font.y_bounds(gid)
            cache[gid] = (math.floor(yb[0]), math.ceil(yb[1])) if yb else (0, 0)
        out[cp] = cache[gid]
    return out
