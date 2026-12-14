"""Read what the guardrails and layout need from a TrueType/OpenType font file, standard library only:
family name, weight class, embedding permission, character coverage and glyph heights.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field
from pathlib import Path

from . import cff


@dataclass
class FontInfo:
    path: str
    family: str                 # typographic family (name ID 16), else legacy family (name ID 1)
    subfamily: str
    weight: int                 # OS/2 usWeightClass
    fs_type: int                # OS/2 embedding permission bits
    codepoints: set[int] = field(repr=False, default_factory=set)
    units_per_em: int = 1000
    cap_height: int = 0         # height of H (else OS/2 sCapHeight), font units
    glyph_y: dict[int, tuple[int, int]] = field(repr=False, default_factory=dict)  # codepoint -> (yMin, yMax), font units
    outline_error: str = ""     # why glyph heights couldn't be read (glyph_y is then empty)

    def ink(self, text: str) -> tuple[float, float]:
        """(highest point above the baseline, lowest point below it) of the text's glyphs, in em (from the outlines)."""
        ys = [self.glyph_y[ord(c)] for c in text if ord(c) in self.glyph_y]
        if not ys:
            return 0.0, 0.0
        return max(y[1] for y in ys) / self.units_per_em, max(-min(y[0] for y in ys), 0) / self.units_per_em

    @property
    def embedding_restricted(self) -> bool:
        # fsType bit 1 (0x0002): "Restricted License embedding" - the font may not be embedded or used in output.
        return bool(self.fs_type & 0x0002) and not (self.fs_type & 0x000C)

    def missing(self, text: str) -> list[str]:
        return sorted({ch for ch in text if not ch.isspace() and ord(ch) not in self.codepoints})


def read(path: str | Path) -> FontInfo:
    data = Path(path).read_bytes()
    if data[:4] == b"ttcf":
        raise ValueError(f"{path}: font collections (.ttc) aren't supported")
    num_tables = struct.unpack_from(">H", data, 4)[0]
    tables = {}
    for i in range(num_tables):
        tag, _, offset, length = struct.unpack_from(">4sIII", data, 12 + 16 * i)
        tables[tag.decode("latin-1")] = (offset, length)
    for t in ("name", "OS/2", "cmap"):
        if t not in tables:
            raise ValueError(f"{path}: no '{t}' table")

    names = _names(data, tables["name"][0])
    off = tables["OS/2"][0]
    os2_version, = struct.unpack_from(">H", data, off)
    weight, = struct.unpack_from(">H", data, off + 4)
    fs_type, = struct.unpack_from(">H", data, off + 8)
    cap, = struct.unpack_from(">h", data, off + 88) if os2_version >= 2 else (0,)
    cmap = _cmap(data, tables["cmap"][0])
    upm, = struct.unpack_from(">H", data, tables["head"][0] + 18) if "head" in tables else (1000,)
    glyph_y, err = {}, ""
    try:
        if "glyf" in tables:
            glyph_y = _glyph_y(data, tables, cmap)
        elif "CFF " in tables or "CFF2" in tables:
            glyph_y = cff.glyph_y(data, tables["CFF " if "CFF " in tables else "CFF2"][0], cmap)
        else:
            err = "no glyf or CFF outline table"
    except (ValueError, IndexError, KeyError, struct.error) as e:
        err = f"couldn't read the outlines: {e}"
    if glyph_y.get(ord("H"), (0, 0))[1] > 0:
        cap = glyph_y[ord("H")][1]  # the outline, not OS/2 sCapHeight: some older fonts declare the wrong value
    return FontInfo(str(path), names.get(16) or names.get(1, ""), names.get(17) or names.get(2, ""),
                    weight, fs_type, set(cmap), upm, cap, glyph_y, err)


def _glyph_y(data: bytes, tables: dict, cmap: dict[int, int]) -> dict[int, tuple[int, int]]:
    """yMin/yMax per codepoint from the glyf table (TrueType outlines)."""
    if not all(t in tables for t in ("loca", "head", "maxp")):
        raise ValueError("glyf without loca/head/maxp")
    long_loca, = struct.unpack_from(">h", data, tables["head"][0] + 50)
    num_glyphs, = struct.unpack_from(">H", data, tables["maxp"][0] + 4)
    loca_off, glyf_off = tables["loca"][0], tables["glyf"][0]
    fmt, size = (">I", 4) if long_loca else (">H", 2)
    def loc(g):
        v, = struct.unpack_from(fmt, data, loca_off + g * size)
        return v if long_loca else v * 2
    out = {}
    for cp, gid in cmap.items():
        if gid >= num_glyphs:
            continue
        start, end = loc(gid), loc(gid + 1)
        if end > start:  # empty glyphs (space) have no outline
            _, _, y_min, _, y_max = struct.unpack_from(">hhhhh", data, glyf_off + start)
            out[cp] = (y_min, y_max)
        else:
            out[cp] = (0, 0)
    return out


def _names(data: bytes, off: int) -> dict[int, str]:
    _, count, str_off = struct.unpack_from(">HHH", data, off)
    out: dict[int, str] = {}
    for i in range(count):
        pid, eid, lang, nid, length, noff = struct.unpack_from(">HHHHHH", data, off + 6 + 12 * i)
        raw = data[off + str_off + noff: off + str_off + noff + length]
        if pid == 3 and eid in (0, 1, 10) and lang == 0x0409:      # Windows, English (US): preferred
            out[nid] = raw.decode("utf-16-be", errors="replace")
        elif pid == 1 and eid == 0 and nid not in out:              # Mac Roman fallback
            out[nid] = raw.decode("mac-roman", errors="replace")
    return out


def _cmap(data: bytes, off: int) -> dict[int, int]:
    _, n = struct.unpack_from(">HH", data, off)
    best = None
    for i in range(n):
        pid, eid, sub = struct.unpack_from(">HHI", data, off + 4 + 8 * i)
        fmt, = struct.unpack_from(">H", data, off + sub)
        rank = {12: 2, 4: 1}.get(fmt, 0) if (pid, eid) in ((3, 1), (3, 10), (0, 3), (0, 4), (0, 6)) else 0
        if rank and (best is None or rank > best[0]):
            best = (rank, off + sub, fmt)
    if best is None:
        raise ValueError("no Unicode cmap subtable (format 4 or 12)")
    _, sub, fmt = best
    cps: dict[int, int] = {}
    if fmt == 4:
        segx2, = struct.unpack_from(">H", data, sub + 6)
        segs = segx2 // 2
        ends = struct.unpack_from(f">{segs}H", data, sub + 14)
        starts = struct.unpack_from(f">{segs}H", data, sub + 16 + segx2)
        deltas = struct.unpack_from(f">{segs}h", data, sub + 16 + 2 * segx2)
        ro_pos = sub + 16 + 3 * segx2
        ranges = struct.unpack_from(f">{segs}H", data, ro_pos)
        for s in range(segs):
            for c in range(starts[s], ends[s] + 1):
                if c == 0xFFFF:
                    continue
                if ranges[s] == 0:
                    gid = (c + deltas[s]) & 0xFFFF
                else:
                    gpos = ro_pos + 2 * s + ranges[s] + 2 * (c - starts[s])
                    gid, = struct.unpack_from(">H", data, gpos)
                    gid = (gid + deltas[s]) & 0xFFFF if gid else 0
                if gid:
                    cps[c] = gid
    else:  # format 12
        ngroups, = struct.unpack_from(">I", data, sub + 12)
        for g in range(ngroups):
            start, end, gid = struct.unpack_from(">III", data, sub + 16 + 12 * g)
            for k, c in enumerate(range(start, end + 1)):
                if gid + k:
                    cps[c] = gid + k
    return cps
