#!/usr/bin/env python3
"""Parse a research PDF into structured JSON with word-level layout evidence.

Unlike a plain text dump, this extracts word coordinates via ``pdftotext
-bbox-layout`` and reconstructs:

  * reading order (single-column and two-column documents),
  * page header / footer separation,
  * table-like regions (aligned word grid),
  * title / abstract / numbered sections / figure & table captions /
    equations / references,
  * a ``pNN-bMMM`` block id plus x/y bounding box for every element.

Everything is traceable back to a page and a spatial block, satisfying the
"核得回" requirement. When a piece cannot be located it is marked ``missing``,
never guessed.

Usage:
    python3 parse_pdf.py --pdf paper.pdf --out parsed.json
"""

import argparse
import json
import os
import re
import subprocess
import sys
from xml.etree import ElementTree as ET


# --------------------------------------------------------------------------- #
# Backends                                                                   #
# --------------------------------------------------------------------------- #

def _pdftotext_bbox(pdf_path):
    out = subprocess.run(
        ["pdftotext", "-bbox-layout", pdf_path, "-"],
        capture_output=True, text=True,
    )
    if out.returncode != 0:
        raise RuntimeError("pdftotext -bbox-layout failed: %s" % out.stderr.strip())
    return out.stdout


def _parse_bbox(html_text):
    """Parse pdftotext -bbox-layout, preserving <flow> (column) structure."""
    html_text = re.sub(r'xmlns="[^"]*"', "", html_text)
    root = ET.fromstring(html_text)
    pages = []
    for pi, pe in enumerate(root.iter("page")):
        width = float(pe.get("width", 0) or 0)
        height = float(pe.get("height", 0) or 0)
        flows = []
        for fe in pe.iter("flow"):
            blocks = []
            for be in fe.iter("block"):
                words = []
                for we in be.iter("word"):
                    t = (we.text or "").strip()
                    if not t:
                        continue
                    words.append({
                        "text": t,
                        "x": float(we.get("xMin", 0) or 0),
                        "y": float(we.get("yMin", 0) or 0),
                        "x2": float(we.get("xMax", 0) or 0),
                        "y2": float(we.get("yMax", 0) or 0),
                    })
                if not words:
                    continue
                blocks.append({
                    "words": words,
                    "text": " ".join(w["text"] for w in words),
                    "x": float(be.get("xMin", 0) or 0),
                    "y": float(be.get("yMin", 0) or 0),
                    "x2": float(be.get("xMax", 0) or 0),
                    "y2": float(be.get("yMax", 0) or 0),
                })
            if blocks:
                flows.append({
                    "blocks": blocks,
                    "x": min(b["x"] for b in blocks),
                    "y": min(b["y"] for b in blocks),
                    "x2": max(b["x2"] for b in blocks),
                    "y2": max(b["y2"] for b in blocks),
                })
        pages.append({"page": pi + 1, "width": width, "height": height,
                      "flows": flows, "words": []})
    return pages


def _read_pdf_pypdf(pdf_path):
    """Fallback without coordinates: one word per token, no layout info."""
    from pypdf import PdfReader
    reader = PdfReader(pdf_path)
    pages = []
    for i, page in enumerate(reader.pages):
        try:
            text = page.extract_text() or ""
        except Exception:
            text = ""
        lines = [ln for ln in text.splitlines() if ln.strip()]
        blocks = [{"words": [], "text": ln, "x": 0, "y": 0, "x2": 0, "y2": 0}
                  for ln in lines]
        pages.append({"page": i + 1, "width": 0, "height": 0,
                      "flows": [blocks], "words": []})
    return pages


def _read_pdf_fitz(pdf_path):
    """PyMuPDF backend: word-level coordinates with reading order.

    Uses ``page.get_text('words')`` which returns (x0, y0, x1, y1, word, block,
    line, word_no). Words are grouped into blocks by (block_no, line_no) so the
    reconstructed ``flows`` carry layout like the pdftotext path.
    """
    import fitz  # PyMuPDF
    doc = fitz.open(pdf_path)
    pages = []
    for i, page in enumerate(doc):
        words = page.get_text("words")
        # group words into (block_no, line_no) runs
        runs = {}
        for w in words:
            x0, y0, x1, y1, wtxt, bno, lno, wno = w[:8]
            wtxt = (wtxt or "").strip()
            if not wtxt:
                continue
            runs.setdefault((bno, lno), []).append(
                {"text": wtxt, "x": x0, "y": y0, "x2": x1, "y2": y1})
        blocks = []
        for (_bno, _lno), ws in sorted(runs.items(), key=lambda kv: (kv[0][0], kv[0][1])):
            blocks.append({
                "words": ws,
                "text": " ".join(x["text"] for x in ws),
                "x": min(x["x"] for x in ws),
                "y": min(x["y"] for x in ws),
                "x2": max(x["x2"] for x in ws),
                "y2": max(x["y2"] for x in ws),
            })
        pages.append({"page": i + 1,
                      "width": page.rect.width, "height": page.rect.height,
                      "flows": [blocks] if blocks else [], "words": []})
    doc.close()
    return pages


def extract_layout(pdf_path):
    """Return (pages, method, warnings)."""
    warnings = []
    try:
        return _parse_bbox(_pdftotext_bbox(pdf_path)), "pdftotext-bbox", warnings
    except Exception as e1:  # noqa: BLE001
        warnings.append("pdftotext-bbox failed: %s" % e1)
        try:
            return _read_pdf_fitz(pdf_path), "pymupdf", warnings
        except Exception as e2:  # noqa: BLE001
            warnings.append("pymupdf failed: %s" % e2)
            try:
                return _read_pdf_pypdf(pdf_path), "pypdf", warnings
            except Exception as e3:  # noqa: BLE001
                warnings.append("pypdf failed: %s" % e3)
                raise RuntimeError(
                    "no PDF text backend (pdftotext-bbox: %s; pymupdf: %s; pypdf: %s)"
                    % (e1, e2, e3))


# --------------------------------------------------------------------------- #
# Layout helpers                                                             #
# --------------------------------------------------------------------------- #

def _detect_split(blocks, page_w):
    """Find a vertical gutter that splits blocks into columns.

    Uses the x-centres of the *narrow* blocks (the widest blocks are often
    full-width titles, abstracts or captions and must not drive the split).
    Candidate gutters are the largest gaps between sorted block x-starts that
    fall inside the central 20%–80% band of the page.
    """
    if page_w <= 0:
        return False, None
    xs = sorted(set(round(b["x"]) for b in blocks if b["x"] > 0))
    if len(xs) < 2:
        return False, None
    lo, hi = page_w * 0.20, page_w * 0.80
    best_gap, best_split = 0.0, None
    for i in range(len(xs) - 1):
        a, b = xs[i], xs[i + 1]
        if a < lo or b > hi:
            continue
        gap = b - a
        if gap > best_gap:
            best_gap, best_split = gap, (a + b) / 2.0
    two_col = (best_split is not None and best_gap > 30
               and page_w * 0.30 < best_split < page_w * 0.70)
    return two_col, best_split


def _tag_columns_and_margins(blocks, page_w, page_h, two_col, split):
    top_band = page_h * 0.06 if page_h else 0
    bottom_band = page_h * 0.94 if page_h else 0
    for b in blocks:
        cx = (b["x"] + b["x2"]) / 2.0
        if two_col and b["x"] < split < b["x2"]:
            b["column"] = -1  # straddles the gutter -> full-width / spanning
        elif two_col:
            b["column"] = 0 if cx < split else 1
        else:
            b["column"] = -1
        b["is_header"] = b["y"] < top_band
        b["is_footer"] = b["y"] > bottom_band
    return blocks


def _detect_split_flows(flows, page_w):
    """Detect the two-column gutter from *narrow* flow x-extents.

    Full-width flows (title/abstract/caption) span the page and must not vote.
    Narrow flows cluster by xMin into a left group (near the left margin) and
    a right group (near the middle). The gutter sits between the rightmost edge
    of the left group and the leftmost edge of the right group.
    """
    if page_w <= 0 or not flows:
        return False, None
    # Table cells are narrow but do not establish text columns. Require
    # substantial prose in narrow flows; otherwise a single-column page with a
    # wide table is incorrectly reordered as full-width -> left -> right.
    narrow = [f for f in flows if (f["x2"] - f["x"]) < page_w * 0.6 and
              sum(len(b.get("text", "")) for b in f.get("blocks", [])) >= 80]
    if len(narrow) < 2:
        return False, None
    xs = sorted(f["x"] for f in narrow)
    # Largest gap between consecutive flow xMin values separates the columns.
    best_gap, boundary = 0.0, None
    for i in range(len(xs) - 1):
        gap = xs[i + 1] - xs[i]
        if gap > best_gap:
            best_gap, boundary = gap, (xs[i] + xs[i + 1]) / 2.0
    if boundary is None or best_gap < 40:
        return False, None
    left = [f for f in narrow if f["x"] < boundary]
    right = [f for f in narrow if f["x"] >= boundary]
    if not left or not right:
        return False, None
    left_max = max(f["x2"] for f in left)
    right_min = min(f["x"] for f in right)
    split = (left_max + right_min) / 2.0
    # The column-separation gap (best_gap) is the strong signal; the gutter
    # between the two columns can be narrow in tightly-set journals, so only
    # require the right column to actually start right of the left column.
    two_col = (best_gap > 40 and right_min > left_max
               and page_w * 0.30 < split < page_w * 0.70)
    return two_col, split


def _tag_flow_columns(flows, page_w, page_h, two_col, split):
    top_band = page_h * 0.06 if page_h else 0
    bottom_band = page_h * 0.94 if page_h else 0
    for f in flows:
        cx = (f["x"] + f["x2"]) / 2.0
        if two_col and f["x"] < split < f["x2"]:
            f["column"] = -1
        elif two_col:
            f["column"] = 0 if cx < split else 1
        else:
            f["column"] = -1
        f["is_header"] = f["y"] < top_band
        f["is_footer"] = f["y"] > bottom_band
    return flows


def _is_grid(run):
    """Conservative: rows have similar word counts AND aligned column x-starts."""
    counts = [len(r["words"]) for r in run]
    if max(counts) - min(counts) > 1:
        return False
    first_x = sorted(round(w["x"]) for w in run[0]["words"])
    if len(first_x) < 3:
        return False
    for ln in run[1:]:
        xs = sorted(round(w["x"]) for w in ln["words"])
        if len(xs) < 3:
            return False
        matched = sum(1 for a in first_x if any(abs(a - b) <= 8 for b in xs))
        if matched < len(first_x) * 0.6:
            return False
    return True


def _detect_table_regions(blocks):
    tables = []
    i, n = 0, len(blocks)
    while i < n:
        if len(blocks[i]["words"]) < 3:
            i += 1
            continue
        j = i
        run = []
        while j < n and len(blocks[j]["words"]) >= 3:
            run.append(blocks[j])
            j += 1
        if len(run) >= 3 and _is_grid(run):
            tables.append({
                "page": run[0].get("page"),
                "block": run[0].get("id"),
                "rows": len(run),
                "columns": max(len(r["words"]) for r in run),
                "cells": [[w["text"] for w in r["words"]] for r in run],
                "x": round(min(l["x"] for l in run), 1),
                "y": round(min(l["y"] for l in run), 1),
                "detected_by": "word-grid",
            })
        i = j
    return tables


def _extract_table_lines(pdf_path, page_num, page_h):
    """Extract horizontal/vertical ruled-line segments via `mutool draw -F trace`."""
    h_segs, v_segs = [], []
    try:
        out = subprocess.run(
            ["mutool", "draw", "-F", "trace", "-o", "-", pdf_path, str(page_num)],
            capture_output=True, text=True, timeout=40,
        )
        if out.returncode != 0:
            return [], []
        trace = out.stdout
    except Exception:
        return [], []
    for stroke in re.findall(r'<stroke_path[^>]*>(.*?)</stroke_path>', trace, re.S):
        pts = re.findall(r'<(?:moveto|lineto)\s+x="([0-9.]+)"\s+y="([0-9.]+)"/>', stroke)
        if len(pts) < 2:
            continue
        # closepath closes the loop back to the first point; append it explicitly.
        if '<closepath/>' in stroke:
            pts.append(pts[0])
        for i in range(len(pts) - 1):
            x1, y1 = float(pts[i][0]), float(pts[i][1])
            x2, y2 = float(pts[i + 1][0]), float(pts[i + 1][1])
            y1, y2 = page_h - y1, page_h - y2  # bottom-origin -> top-origin
            if abs(y1 - y2) < 1.5:
                h_segs.append((min(x1, x2), max(x1, x2), (y1 + y2) / 2.0))
            elif abs(x1 - x2) < 1.5:
                v_segs.append(((x1 + x2) / 2.0, min(y1, y2), max(y1, y2)))
    return h_segs, v_segs


def _cluster_1d(vals, tol=4.0):
    vals = sorted(vals)
    clusters = []
    for v in vals:
        if clusters and abs(v - clusters[-1]) <= tol:
            clusters[-1] = (clusters[-1] + v) / 2.0
        else:
            clusters.append(v)
    return clusters


def _band_index(v, boundaries):
    if not boundaries or v < boundaries[0] or v > boundaries[-1]:
        return None
    for i in range(len(boundaries) - 1):
        if boundaries[i] <= v <= boundaries[i + 1]:
            return i
    return None


def _detect_ruled_tables(page, pdf_path):
    """Reconstruct table cells from ruled lines + word coordinates."""
    page_h = page["height"] or 792
    h_segs, v_segs = _extract_table_lines(pdf_path, page["page"], page_h)
    if len(h_segs) < 2 or len(v_segs) < 2:
        return []
    h_lines = _cluster_1d([s[2] for s in h_segs])
    v_lines = _cluster_1d([s[0] for s in v_segs])
    if len(h_lines) < 2 or len(v_lines) < 2:
        return []
    words = [w for rb in page.get("_raw_blocks", []) for w in rb.get("words", [])]
    grid = {}
    for w in words:
        cx = (w["x"] + w["x2"]) / 2.0
        cy = (w["y"] + w["y2"]) / 2.0
        ri = _band_index(cy, h_lines)
        ci = _band_index(cx, v_lines)
        if ri is not None and ci is not None:
            grid.setdefault((ri, ci), []).append(w["text"])
    if not grid:
        return []
    nrows = max(r for r, _ in grid) + 1
    ncols = max(c for _, c in grid) + 1
    cells = [["" for _ in range(ncols)] for _ in range(nrows)]
    for (r, c), ws in grid.items():
        cells[r][c] = " ".join(ws)
    return [{
        "page": page["page"],
        "rows": nrows,
        "columns": ncols,
        "cells": cells,
        "x": round(min(v_lines), 1),
        "y": round(min(h_lines), 1),
        "x2": round(max(v_lines), 1),
        "y2": round(max(h_lines), 1),
        "detected_by": "ruled-lines",
    }]


# --------------------------------------------------------------------------- #
# Structural analysis                                                        #
# --------------------------------------------------------------------------- #

_HEADING_RE = re.compile(
    r"^\s*((?:\d{1,2})(?:\.\d{1,2})*\.?)\s+([A-Z][A-Za-z0-9 ,'&/\-:.()]{2,60})\s*$"
)
_ROMAN_HEAD_RE = re.compile(
    r"^\s*([IVXL]{1,6}\.?)\s+([A-Z][A-Za-z0-9 ,'&/\-:.()]{2,60})\s*$"
)
_CJK_HEAD_RE = re.compile(r"^\s*([一二三四五六七八九十]{1,3})[、．.]\s*([\u4e00-\u9fffA-Za-z0-9 ，、/\-:]{2,50})\s*$")
_UNNUMBERED_HEAD_RE = re.compile(
    r"^\s*(Introduction|Background|Methods?|Methodology|Experimental|Results?|Discussion|Conclusions?|"
    r"Related Work|Materials and Methods|Results and Discussion)\s*$", re.IGNORECASE
)
_ABSTRACT_RE = re.compile(r"^\s*(abstract|摘要)\b", re.IGNORECASE)
_REFERENCE_HEAD_RE = re.compile(r"^\s*(references|bibliography|参考文献)\b", re.IGNORECASE)
_FIGURE_RE = re.compile(
    r"(?m)^\s*(f\s*i\s*g\s*u\s*r\s*e\s+\d+|f\s*i\s*g\s*\.?\s*\d+)[:.\s]*(.{3,200})$",
    re.IGNORECASE,
)
_TABLE_RE = re.compile(
    r"(?m)^\s*(t\s*a\s*b\s*l\s*e\s*\.?\s*(\d+|[IVXLC]+))[:.\s]*(.{3,200})$",
    re.IGNORECASE,
)
_EQUATION_RE = re.compile(r"\(\s*(\d+(?:\.\d+)?)\s*\)\s*[.;,]?$")
_REF_ITEM_RE = re.compile(r"^\s*\[\s*(\d+(?:\s*[,\-–]\s*\d+)*)\s*\]")


def _filter_section_sequence(sections):
    """Reject figure labels masquerading as split numeric headings."""
    out = []
    current_top = None
    for sec in sections:
        number = str(sec.get("number") or "").rstrip(".")
        if not re.fullmatch(r"\d+(?:\.\d+)*", number):
            out.append(sec)
            continue
        parts = [int(x) for x in number.split(".")]
        if len(parts) == 1:
            # Conventional papers advance the top level by one. A first numbered
            # section may be 2 when an unnumbered Introduction preceded it.
            if current_top is not None and parts[0] != current_top + 1:
                continue
            if current_top is None and parts[0] > 2:
                continue
            current_top = parts[0]
            out.append(sec)
        else:
            if current_top is None or parts[0] != current_top or parts[-1] <= 0:
                continue
            out.append(sec)
    return out


# Journal masthead / bibliographic furniture that is NOT the paper title.
_MASTHEAD_RE = re.compile(
    r"(ScienceDirect|journal homepage|www\.|http|doi\.org|Received|Accepted|"
    r"Available online|Contents lists|Elsevier|©|Copyright|ISSN|Vol\.|Issue|"
    r"arXiv\s*:|Conference on Neural|Proceedings of|Journal of)", 
    re.IGNORECASE,
)


_AFFIL_KEYS = ("university", "institute", "school", "department", "college",
               "laboratory", "academy", "center", "centre", "hospital",
               "research", "ltd", "inc", "china", "usa", "univ", "dept",
               "engineering", "science", "technology")


def _looks_like_affiliation(text):
    tl = text.lower()
    return any(k in tl for k in _AFFIL_KEYS)


def _looks_like_authors(text):
    if re.search(r"\d", text):
        return False
    if len(text) > 140:
        return False
    return ("," in text or re.search(r"\band\b", text, re.IGNORECASE)) \
        and bool(re.match(r"^[A-Z\u00c0-\u017f]", text.strip()))


def _denoise(text):
    fixes = (
        ("Table", r"t\s*a\s*b\s*l\s*e\b"),
        ("Figure", r"f\s*i\s*g\s*u\s*r\s*e\b"),
        ("Abstract", r"a\s*b\s*s\s*t\s*r\s*a\s*c\s*t\b"),
        ("References", r"r\s*e\s*f\s*e\s*r\s*e\s*n\s*c\s*e\s*s\b"),
        ("Bibliography", r"b\s*i\s*b\s*l\s*i\s*o\s*g\s*r\s*a\s*p\s*h\s*y\b"),
        ("Introduction", r"i\s*n\s*t\s*r\s*o\s*d\s*u\s*c\s*t\s*i\s*o\s*n\b"),
        ("Methods", r"m\s*e\s*t\s*h\s*o\s*d\s*s\b"),
        ("Results", r"r\s*e\s*s\s*u\s*l\s*t\s*s\b"),
        ("Discussion", r"d\s*i\s*s\s*c\s*u\s*s\s*s\s*i\s*o\s*n\b"),
        ("Conclusion", r"c\s*o\s*n\s*c\s*l\s*u\s*s\s*i\s*o\s*n\b"),
    )
    for word, pat in fixes:
        text = re.sub(pat, lambda m: word if m.group(0)[:1].isupper() else word.lower(),
                      text, flags=re.IGNORECASE)
    return _fix_kerning(text)


# Kerning artefacts: PDFs often split a subscript from its element/unit
# ("WO 3", "cm 2", "10 3"). Reattach a standalone number that directly follows
# an element symbol, a unit, or another number — but never a normal word.
_ELEMENT_RE = re.compile(
    r"\b([A-Z][a-z]?|[A-Z])\s+(\d{1,2}(?:[.,]\d+)?)\b"
)
_UNIT_RE = re.compile(
    r"\b(cm|mm|nm|µm|μm|m|kg|g|s|V|A|W|Hz|eV|K|°C|Ω|F|N|Pa|mol|M)\s+(\d{1,2}(?:[.,]\d+)?)\b"
)


def _fix_kerning(text):
    # Reattach a number to the immediately preceding chemical-element token,
    # but only when the token is short and looks like an element symbol
    # (avoids joining "et al 24" style reference fragments).
    def _elem(m):
        sym = m.group(1)
        # Restrict to known element symbols (single uppercase, or uppercase+lowercase).
        if sym in _KNOWN_ELEMENTS:
            return "%s%s" % (sym, m.group(2))
        return m.group(0)

    def _formula_prefix(m):
        symbols = re.findall(r"[A-Z][a-z]?", m.group(1))
        if len(symbols) >= 2 and all(s in _KNOWN_ELEMENTS for s in symbols):
            return "".join(symbols) + m.group(2)
        return m.group(0)

    text = re.sub(r"\b((?:[A-Z][a-z]?)+)\s+(\d{1,2})\b", _formula_prefix, text)
    text = _ELEMENT_RE.sub(_elem, text)
    text = _UNIT_RE.sub(lambda m: "%s%s" % (m.group(1), m.group(2)), text)
    return text


_KNOWN_ELEMENTS = set("""
H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn
Ga Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La
Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi
Po At Rn Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr
""".split())


def _block_id(page, seq):
    return "p%02d-b%03d" % (page, seq)


def analyze(pages, pdf_path=None):
    structure = {
        "title": None, "authors": None, "abstract": None, "sections": [],
        "figures": [], "tables": [], "formulas": [], "references": None,
    }

    for page in pages:
        # Normalize flows to a uniform {blocks, x, y, x2, y2} structure. The
        # pdftotext backend already stores dicts; fitz/pypdf store a single
        # list of blocks, so wrap it.
        flows = []
        for flow in page.get("flows", []):
            if isinstance(flow, dict) and "blocks" in flow:
                flows.append(flow)
            elif isinstance(flow, list) and flow:
                flows.append({
                    "blocks": flow,
                    "x": min(b["x"] for b in flow),
                    "y": min(b["y"] for b in flow),
                    "x2": max(b["x2"] for b in flow),
                    "y2": max(b["y2"] for b in flow),
                })
        raw_blocks = [b for f in flows for b in f["blocks"]]
        if not raw_blocks:
            # No text layer (scanned page) — flag for OCR, one empty block.
            page["no_text_layer"] = True
            raw_blocks = [{"words": [], "text": "", "x": 0, "y": 0, "x2": 0, "y2": 0}]
        elif all(not b.get("text", "").strip() for b in raw_blocks):
            page["no_text_layer"] = True
        else:
            page["no_text_layer"] = False
        page_w = page["width"] or 612
        page_h = page["height"] or 792

        # Column detection at the FLOW level. Flows already group text into
        # layout bands, so their x-extents are a far more reliable gutter
        # signal than individual block x-starts (full-width blocks would skew
        # a block-level split).
        two_col, split = _detect_split_flows(flows, page_w)
        _tag_flow_columns(flows, page_w, page_h, two_col, split)

        # Reading order: full-width flows (y) -> left column (y) -> right
        # column (y). This is the standard academic two-column reading order
        # (read the whole left column, then the right), not pdftotext's
        # band-by-band alternation.
        if two_col:
            full = [f for f in flows if f["column"] == -1]
            left = [f for f in flows if f["column"] == 0]
            right = [f for f in flows if f["column"] == 1]
            ordered_flows = (sorted(full, key=lambda f: f["y"])
                             + sorted(left, key=lambda f: f["y"])
                             + sorted(right, key=lambda f: f["y"]))
        else:
            ordered_flows = sorted(flows, key=lambda f: f["y"])

        # Flatten back to blocks, tagging each with its flow's column and its
        # own header/footer margin flags.
        raw_blocks = []
        for fi, f in enumerate(ordered_flows):
            for b in f["blocks"]:
                b["column"] = f["column"]
                b["_flow"] = fi
                b["is_header"] = f.get("is_header", False) or (b["y"] < page_h * 0.06 if page_h else False)
                b["is_footer"] = f.get("is_footer", False) or (b["y"] > page_h * 0.94 if page_h else False)
                raw_blocks.append(b)

        blocks = []
        for i, b in enumerate(raw_blocks):
            bid = _block_id(page["page"], i + 1)
            b["page"] = page["page"]
            b["id"] = bid
            blocks.append({
                "id": bid, "text": b["text"], "text_clean": _denoise(b["text"]),
                "x": round(b["x"], 1), "y": round(b["y"], 1),
                "x2": round(b["x2"], 1), "y2": round(b["y2"], 1),
                "column": b.get("column", -1), "is_header": b.get("is_header", False),
                "is_footer": b.get("is_footer", False), "kind": "text",
                "n_words": len(b.get("words", [])),
            })
        page["blocks"] = blocks
        page["_raw_blocks"] = raw_blocks  # keep word-level data for table detection
        page["columns"] = {"two_col": two_col, "split": round(split, 1) if split else None,
                           "n_flows": len(flows)}

    all_blocks = [b for p in pages for b in p["blocks"]]

    # Some publishers split the section number and its title into two adjacent
    # text blocks (common in arXiv/ACL layouts). Build one heading map first so
    # authors, abstract and section extraction share exactly the same skeleton.
    heading_info = {}
    split_title_ids = set()
    for i, b in enumerate(all_blocks):
        if b["id"] in split_title_ids:
            continue
        clean = b["text_clean"]
        m = _HEADING_RE.match(clean) or _ROMAN_HEAD_RE.match(clean) or _CJK_HEAD_RE.match(clean)
        if m and not _looks_like_affiliation(m.group(2)):
            heading_info[b["id"]] = (m.group(1), m.group(2).strip())
            continue
        um = _UNNUMBERED_HEAD_RE.match(clean)
        if um:
            heading_info[b["id"]] = ("", um.group(1).strip())
            continue
        if re.fullmatch(r"(?:\d{1,2})(?:\.\d{1,2})*\.?", clean):
            # The number and title may sit in different pdftotext flows, so
            # match by page + baseline + horizontal proximity, not list order.
            candidates = []
            for nxt in all_blocks:
                title_text = nxt["text_clean"]
                same_band = (nxt["id"].split("-")[0] == b["id"].split("-")[0] and
                             abs((nxt.get("y") or 0) - (b.get("y") or 0)) <= 3)
                if (same_band and (nxt.get("x") or 0) >= (b.get("x") or 0) and
                        re.fullmatch(r"[A-Z][A-Za-z0-9 ,'&/\-:.()]{2,70}", title_text)
                        and not _looks_like_affiliation(title_text)):
                    candidates.append(nxt)
            if candidates:
                nxt = min(candidates, key=lambda x: (x.get("x") or 0) - (b.get("x") or 0))
                heading_info[b["id"]] = (clean, nxt["text_clean"].strip())
                split_title_ids.add(nxt["id"])
    for bid in split_title_ids:
        heading_info.pop(bid, None)

    # ---- title: largest-font substantial block on the first page ----
    # Journal mastheads ("ScienceDirect", "journal homepage", DOIs, received
    # dates) and the journal name itself (a short, large-font banner near the
    # top) must not be mistaken for the paper title. The paper title is the
    # largest-font block below the top banner that has several words.
    title = None
    title_rank = -1
    for p in pages:
        if p["page"] != 1:
            break
        ph = p["height"] or 0
        for b in p.get("_raw_blocks", []):
            t = (b.get("text") or "").strip()
            words = b.get("words") or []
            if len(t) < 8 or len(words) < 5:
                continue
            if b.get("is_header") or b.get("is_footer"):
                continue
            if _MASTHEAD_RE.search(t):
                continue
            if b.get("id") in heading_info:
                continue
            mean_h = sum((w["y2"] - w["y"]) for w in words) / len(words)
            if mean_h > title_rank:
                title_rank = mean_h
                title = {"text": _fix_kerning(t), "page": p["page"],
                         "block": b.get("id", _block_id(p["page"], 0)),
                         "x": b["x"], "y": b["y"], "_height": round(mean_h, 1)}
    if title:
        title.pop("_height", None)
        structure["title"] = title

    # ---- authors / affiliations: front matter between title and abstract ----
    front = []
    for b in all_blocks:
        t = b["text"].strip()
        if _ABSTRACT_RE.match(b["text_clean"]):
            break
        if structure["title"] and b["id"] == structure["title"]["block"]:
            continue
        if b["id"] in heading_info:
            break
        if t:
            front.append(b)
    authors = {"names": [], "affiliations": [], "blocks": []}
    for b in front:
        t = b["text"].strip()
        pg = b["id"].split("-")[0].lstrip("p")
        if _looks_like_affiliation(t):
            authors["affiliations"].append({"text": t, "page": pg, "block": b["id"]})
            authors["blocks"].append(b["id"])
        elif _looks_like_authors(t):
            authors["names"].append({"text": t, "page": pg, "block": b["id"]})
            authors["blocks"].append(b["id"])
    if authors["names"] or authors["affiliations"]:
        structure["authors"] = authors

    # ---- abstract ----
    for idx, b in enumerate(all_blocks):
        if _ABSTRACT_RE.match(b["text_clean"]):
            body = []
            for b2 in all_blocks[idx + 1:]:
                if b2["id"] in heading_info:
                    break
                if b2.get("is_header") or b2.get("is_footer"):
                    continue
                if _MASTHEAD_RE.search(b2["text"]):
                    continue
                if re.match(r"^\s*[∗*†‡]|^\s*Equal contribution\b", b2["text"], re.I):
                    continue
                body.append({"text": b2["text"], "block": b2["id"], "page": b2["id"].split("-")[0].lstrip("p")})
                if len(body) >= 40:
                    break
            structure["abstract"] = {"page": body[0]["page"] if body else b["id"].split("-")[0].lstrip("p"),
                                     "block": body[0]["block"] if body else b["id"], "lines": body}
            break

    # ---- sections / figures / tables / formulas / references ----
    refs = []
    collecting = False
    for b in all_blocks:
        t = b["text"].strip()
        clean = b["text_clean"]
        if _REFERENCE_HEAD_RE.match(clean):
            collecting = True
            structure["references"] = {"page": b["id"].split("-")[0].lstrip("p"),
                                       "block": b["id"], "items": []}
            continue
        if collecting:
            if b.get("is_header") or b.get("is_footer"):
                continue
            if not t:
                continue
            m = _REF_ITEM_RE.match(clean)
            if m:
                refs.append({"id": m.group(1), "text": t,
                             "page": b["id"].split("-")[0].lstrip("p"),
                             "block": b["id"]})
            elif refs:
                # continuation line of the previous reference entry
                refs[-1]["text"] += " " + t
            continue
        heading = heading_info.get(b["id"])
        if heading:
            structure["sections"].append({
                "number": heading[0], "title": heading[1],
                "page": b["id"].split("-")[0].lstrip("p"), "block": b["id"],
                "x": b["x"], "y": b["y"],
            })
            continue
        fm = _FIGURE_RE.match(clean)
        tm = _TABLE_RE.match(clean)
        if fm:
            structure["figures"].append({
                "id": re.sub(r"\s+", " ", fm.group(1)).strip(),
                "caption": fm.group(2).strip(), "page": b["id"].split("-")[0].lstrip("p"),
                "block": b["id"], "x": b["x"], "y": b["y"],
            })
        elif tm:
            structure["tables"].append({
                "id": re.sub(r"\s+", " ", tm.group(1)).strip(),
                "caption": tm.group(3).strip(), "page": b["id"].split("-")[0].lstrip("p"),
                "block": b["id"], "x": b["x"], "y": b["y"],
            })
        em = _EQUATION_RE.search(t)
        if em and len(t) > 6:
            structure["formulas"].append({
                "id": em.group(1), "text": t, "page": b["id"].split("-")[0].lstrip("p"),
                "block": b["id"],
            })
    structure["sections"] = _filter_section_sequence(structure["sections"])
    if structure["references"]:
        structure["references"]["items"] = refs

    # ---- formulas: catch fragmented equations ----
    # PDF extractors often split an equation and its number into separate
    # blocks ("D =", "Kλ/βcosθ", "(1)"). Rejoin a standalone "(n)" with the
    # nearest preceding short math-symbol block on the same page.
    _EQNUM_ONLY_RE = re.compile(r"^\s*\(\s*(\d+(?:\.\d+)?)\s*\)\s*$")
    _FORMULA_SYMBOL_RE = re.compile(
        r"[=±×≈∑∫√ΔλβθαμσρωΩ∂∇≤≥→⟨⟩½¼⅔·]"
    )
    seen_formula_ids = set(f["block"] for f in structure["formulas"])
    for idx, b in enumerate(all_blocks):
        t = b["text"].strip()
        m = _EQNUM_ONLY_RE.match(t)
        if not m:
            continue
        for j in range(idx - 1, max(-1, idx - 5), -1):
            prev = all_blocks[j]
            pt = (prev.get("text") or "").strip()
            if prev.get("page") != b.get("page"):
                break
            if len(pt) < 100 and _FORMULA_SYMBOL_RE.search(pt) \
                    and prev["id"] not in seen_formula_ids:
                structure["formulas"].append({
                    "id": m.group(1), "text": pt + "  " + t,
                    "page": b["id"].split("-")[0].lstrip("p"),
                    "block": prev["id"] + "," + b["id"],
                })
                seen_formula_ids.add(prev["id"])
                break
            if len(pt) > 100:
                break

    # ---- table regions: ruled-lines first (real cell boundaries), then word-grid ----
    seen_tables = set()
    for page in pages:
        word_tables = _detect_table_regions(page.get("_raw_blocks", []))
        page_text = "\n".join(b.get("text", "") for b in page.get("blocks", []))
        table_hint = bool(word_tables) or bool(re.search(r"\bTable\s+\d+|表\s*\d+", page_text, re.I))
        if pdf_path and table_hint:
            for tb in _detect_ruled_tables(page, pdf_path):
                key = (tb["page"], tb["y"], tb["x"])
                if key not in seen_tables:
                    seen_tables.add(key)
                    structure["tables"].append(tb)
        for tb in word_tables:
            key = (tb.get("page"), tb.get("y"), tb.get("x"))
            if key not in seen_tables:
                seen_tables.add(key)
                structure["tables"].append(tb)

    return structure


def write_parsed(pdf_path, pages, method, warnings, structure, out_path):
    payload = {
        "source": {"pdf": os.path.abspath(pdf_path), "page_count": len(pages),
                   "extraction": method},
        "warnings": warnings,
        "pages": [{"page": p["page"], "width": p["width"], "height": p["height"],
                   "columns": p.get("columns", {}),
                   "no_text_layer": p.get("no_text_layer", False),
                   "blocks": p["blocks"]} for p in pages],
        "structure": structure,
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    return payload


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    if not os.path.isfile(args.pdf):
        print("ERROR: pdf not found: %s" % args.pdf, file=sys.stderr)
        return 2
    pages, method, warnings = extract_layout(args.pdf)
    structure = analyze(pages, pdf_path=args.pdf)
    write_parsed(args.pdf, pages, method, warnings, structure, args.out)
    print("parsed %d pages via %s" % (len(pages), method))
    print("sections=%d figures=%d tables=%d formulas=%d refs=%d" % (
        len(structure["sections"]), len(structure["figures"]),
        len(structure["tables"]), len(structure["formulas"]),
        len(structure["references"]["items"]) if structure["references"] else 0))
    print("wrote %s" % args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
