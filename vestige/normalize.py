"""Text normalisation that undoes common obfuscation while keeping a map back to source offsets."""
from __future__ import annotations

import re
import unicodedata

# (pattern, replacement). Only bracketed/explicit forms: a bare " at " or " dot " in prose is ambiguous,
# so " dot " is only replaced between word characters that look like a hostname.
_REPLACEMENTS = [
    (re.compile(r"hxxps", re.I), "https"),
    (re.compile(r"hxxp", re.I), "http"),
    (re.compile(r"\s*[\[\(\{]\s*(?:\.|dot)\s*[\]\)\}]\s*", re.I), "."),
    (re.compile(r"(?<=[a-z0-9])\s+dot\s+(?=(?:com|in|net|org|co|xyz|top|site|online|shop|store|info|live|app|vip|club|click)\b)", re.I), "."),
    (re.compile(r"\s*[\[\(\{]\s*(?:@|at)\s*[\]\)\}]\s*", re.I), "@"),
    (re.compile(r"\[:\]"), ":"),
    (re.compile(r"[\u200b\u200c\u200d\ufeff]"), ""),
    # "name @ okaxis": close the gap only when a name of 3+ characters sits directly before the @
    (re.compile(r"(?<=[a-z0-9._-]{3})\s+@\s+(?=[a-z])", re.I), "@"),
]


def normalise(text: str) -> tuple[str, list[int]]:
    """Return (clean_text, offset_map) where offset_map[i] is the source index of clean_text[i]."""
    text = text or ""
    cur = unicodedata.normalize("NFKC", text)
    # Tamil and other Indian-script digits become ASCII digits one for one, so offsets are unchanged
    cur = "".join(str(unicodedata.digit(ch)) if ch > "\x7f" and unicodedata.category(ch) == "Nd" else ch for ch in cur)
    offsets = list(range(len(cur))) if len(cur) == len(text) else _fallback_map(text, cur)
    for pat, rep in _REPLACEMENTS:
        out, omap, pos = [], [], 0
        for m in pat.finditer(cur):
            out.append(cur[pos:m.start()])
            omap.extend(offsets[pos:m.start()])
            out.append(rep)
            anchor = offsets[m.start()] if m.start() < len(offsets) else len(text)
            omap.extend([anchor] * len(rep))
            pos = m.end()
        out.append(cur[pos:])
        omap.extend(offsets[pos:])
        cur, offsets = "".join(out), omap
    return cur, offsets


def _fallback_map(src: str, dst: str) -> list[int]:
    # NFKC changed length (rare: ligatures, full-width forms). Map proportionally.
    if not dst:
        return []
    ratio = len(src) / len(dst)
    return [min(int(i * ratio), max(len(src) - 1, 0)) for i in range(len(dst))]


def span_to_source(omap: list[int], start: int, end: int, src_len: int) -> tuple[int, int]:
    if not omap:
        return 0, 0
    s = omap[min(start, len(omap) - 1)]
    e = omap[end - 1] + 1 if end - 1 < len(omap) else src_len
    return s, max(e, s)


def canonical(value: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value or "")).lower()
