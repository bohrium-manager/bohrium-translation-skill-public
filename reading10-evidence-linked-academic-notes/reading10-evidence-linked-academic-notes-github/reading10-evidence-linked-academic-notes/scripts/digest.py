#!/usr/bin/env python3
"""Token-bounded, addressable views of parsed.json for evidence-first reading."""
import argparse
import json
import re
from verify_notes import load_json, section_ranges


def block_text(b):
    return b.get("text") or b.get("text_clean") or ""


def all_blocks(parsed):
    out = []
    for p in parsed.get("pages", []):
        for b in p.get("blocks", []):
            if not b.get("is_header") and not b.get("is_footer"):
                out.append((p.get("page"), b))
    return out


def print_block(page, b):
    print("[block=%s | page=%s | kind=%s]" % (b.get("id"), page, b.get("kind") or "text"))
    print(block_text(b).strip())


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--parsed", required=True)
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--card", action="store_true")
    ap.add_argument("--reading-pack", action="store_true", help="sequential full-paper blocks with one global budget/cursor")
    ap.add_argument("--section", action="append", default=[], help="section_id/number/title; repeatable")
    ap.add_argument("--numbers", action="store_true")
    ap.add_argument("--tables", action="store_true")
    ap.add_argument("--block", help="show one block and its neighbours")
    ap.add_argument("--context", type=int, default=1)
    ap.add_argument("--offset", type=int, default=0, help="block offset within each selected section")
    ap.add_argument("--max-chars", type=int, default=7000)
    args = ap.parse_args(argv)
    p = load_json(args.parsed)
    st = p.get("structure", {})
    sections = section_ranges(p)
    blocks = all_blocks(p)
    bmap = {b.get("id"): (page, b) for page, b in blocks}

    if args.list or not any((args.card, args.reading_pack, args.section, args.numbers, args.tables, args.block)):
        print("SOURCE %s | pages=%s | sha256=%s" % (
            (p.get("source") or {}).get("pdf"), (p.get("source") or {}).get("page_count"),
            (p.get("source") or {}).get("sha256")))
        for s in sections:
            print("%s | %s %s | pages %s-%s | blocks=%d chars=%d" % (
                s["section_id"], s["number"], s["title"], s["page_start"], s["page_end"],
                len(s["block_ids"]), len(s["text"])))
    if args.card:
        print("TITLE:", (st.get("title") or {}).get("text") or "not_detected")
        authors = st.get("authors") or {}
        print("AUTHORS:", "; ".join(x.get("text", "") for x in authors.get("names", [])) or "not_detected")
        print("AFFILIATIONS:", "; ".join(x.get("text", "") for x in authors.get("affiliations", [])) or "not_detected")
        abstract = st.get("abstract") or {}
        print("ABSTRACT_ANCHOR: block=%s page=%s" % (abstract.get("block"), abstract.get("page")))
        for line in abstract.get("lines", []):
            if isinstance(line, dict):
                print("[block=%s | page=%s]" % (line.get("block"), line.get("page")))
                print(line.get("text", ""))
            elif isinstance(line, (list, tuple)): print(line[0])
            else: print(line)
        print("FIGURES:", len(st.get("figures") or []), "TABLES:", len(st.get("tables") or []),
              "FORMULAS:", len(st.get("formulas") or []))
    if args.reading_pack:
        flat = []
        for sec in sections:
            flat.append(("heading", sec, None))
            for bid in sec.get("block_ids") or []:
                if bid in bmap: flat.append(("block", sec, bid))
        start = max(0, args.offset)
        print("READING_PACK_CURSOR=%d TOTAL_UNITS=%d MAX_CHARS=%d" % (start, len(flat), args.max_chars))
        used, next_cursor = 0, None
        for idx in range(start, len(flat)):
            kind, sec, bid = flat[idx]
            if kind == "heading":
                text = "=== SECTION %s | %s %s ===" % (sec["section_id"], sec["number"], sec["title"])
                size = len(text) + 5
            else:
                _page, block = bmap[bid]
                text = block_text(block)
                size = len(text) + 100
            if idx > start and used + size > args.max_chars:
                next_cursor = idx; break
            if kind == "heading": print("\n" + text)
            else:
                page, block = bmap[bid]
                print_block(page, block)
            used += size
            if size > args.max_chars: print("NOTICE: single block exceeded the budget; no text was truncated")
        next_cursor = len(flat) if next_cursor is None and used else next_cursor
        print("READING_PACK_USED=%d NEXT_OFFSET=%s" % (used, next_cursor if next_cursor is not None else "DONE"))
    if args.section:
        for query in args.section:
            matches = [s for s in sections if query in (s["section_id"], s["number"], s["title"])]
            if not matches:
                print("SECTION_NOT_FOUND:", query); continue
            s = matches[0]
            print("\n=== %s | %s %s | pages %s-%s ===" % (
                s["section_id"], s["number"], s["title"], s["page_start"], s["page_end"]))
            ids = s["block_ids"]
            used, shown, next_offset = 0, 0, None
            for i, bid in enumerate(ids[args.offset:], start=args.offset):
                page, b = bmap.get(bid, (None, None))
                if b is None: continue
                size = len(block_text(b)) + 80
                if shown and used + size > args.max_chars:
                    next_offset = i; break
                print_block(page, b); used += size; shown += 1
            if next_offset is not None:
                print("CONTINUE: --section %s --offset %d" % (s["section_id"], next_offset))
    if args.numbers:
        print("\n=== NUMERIC / RESULT EVIDENCE ===")
        count, used = 0, 0
        for page, b in blocks:
            text = block_text(b)
            if re.search(r"\d", text) and count < 100 and used < args.max_chars:
                print_block(page, b); count += 1; used += len(text) + 80
        print("NUMERIC_BLOCKS_SHOWN:", count)
    if args.tables:
        print("\n=== FIGURE / TABLE / FORMULA EVIDENCE ===")
        for fig in st.get("figures") or []:
            print("FIGURE %s | page=%s block=%s\n%s" % (fig.get("id"), fig.get("page"), fig.get("block"), fig.get("caption")))
        for tab in st.get("tables") or []:
            print("TABLE page=%s block=%s detected_by=%s rows=%s columns=%s" % (
                tab.get("page"), tab.get("block"), tab.get("detected_by"), tab.get("rows"), tab.get("columns")))
            if tab.get("caption"): print(tab.get("caption"))
            for row in (tab.get("cells") or [])[:30]: print(" | ".join(str(c or "") for c in row))
        for eq in st.get("formulas") or []:
            print("FORMULA %s | page=%s block=%s\n%s" % (eq.get("id"), eq.get("page"), eq.get("block"), eq.get("text")))
    if args.block:
        idx = next((i for i, (_, b) in enumerate(blocks) if b.get("id") == args.block), None)
        if idx is None:
            print("BLOCK_NOT_FOUND:", args.block)
        else:
            for page, b in blocks[max(0, idx - args.context):idx + args.context + 1]: print_block(page, b)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
