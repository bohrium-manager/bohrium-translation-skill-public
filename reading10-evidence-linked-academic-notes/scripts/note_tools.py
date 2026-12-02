#!/usr/bin/env python3
"""Search a note index and compare multiple papers without third-party packages."""
import argparse
import csv
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path


def tokens(text):
    text = str(text or "").lower()
    words = re.findall(r"[a-z0-9]+(?:[._+-][a-z0-9]+)*", text)
    result = list(words)
    for seq in re.findall(r"[\u4e00-\u9fff]+", text):
        result.extend(seq)
        if len(seq) > 1: result.extend(seq[i:i + 2] for i in range(len(seq) - 1))
    return result


def _strict_loads(text):
    return json.loads(text, parse_constant=lambda x: (_ for _ in ()).throw(ValueError("non-finite JSON: " + x)))


def load_index(path):
    with open(path, encoding="utf-8") as f:
        return [_strict_loads(line) for line in f if line.strip()]


def search(index_path, query, kind=None, k=8, include_unverified=False):
    docs = load_index(index_path)
    if not include_unverified:
        docs = [d for d in docs if d.get("usable") is True and d.get("run_status") == "success"
                and d.get("verification_status") == "pass"]
    if kind: docs = [d for d in docs if d.get("kind") == kind]
    q = tokens(query)
    if not q: return []
    doc_tokens = [tokens(" ".join(str(d.get(key) or "") for key in ("term", "text", "conditions")) + " " +
                         " ".join(d.get("aliases") or [])) for d in docs]
    df = Counter()
    for ts in doc_tokens: df.update(set(ts))
    avg = sum(map(len, doc_tokens)) / max(1, len(doc_tokens))
    rows = []
    for d, ts in zip(docs, doc_tokens):
        counts = Counter(ts); score = 0.0
        for term in q:
            if term not in counts: continue
            n = df[term]; idf = math.log(1 + (len(docs) - n + 0.5) / (n + 0.5))
            tf = counts[term]
            score += idf * (tf * 2.2) / (tf + 1.2 * (0.25 + 0.75 * len(ts) / max(1, avg)))
            if term in tokens(d.get("term")): score += 0.8 * idf
        if score > 0:
            rows.append((score, d))
    rows.sort(key=lambda x: (-x[0], str(x[1].get("id"))))
    return [{"score": round(score, 4), **d} for score, d in rows[:k]]


def load_card(path):
    d = _strict_loads(Path(path).read_text(encoding="utf-8"))
    verification_path = Path(path).with_name("verification.json")
    verification = "unknown"
    if verification_path.is_file():
        verification = (_strict_loads(verification_path.read_text(encoding="utf-8")).get("status") or "unknown")
    return d.get("paper_card") or {}, d.get("doc") or {}, d.get("source_sha256") or "unknown", verification


def card_text(value):
    values = value if isinstance(value, list) else [value]
    parts = []
    for v in values:
        if isinstance(v, dict):
            text = v.get("text") or v.get("value") or ""
            if v.get("status") == "not_reported": text = "未报告：" + str(v.get("reason") or "")
            if v.get("conditions"): text += "（条件：" + str(v["conditions"]) + "）"
            parts.append(text)
        else: parts.append(str(v or ""))
    return "；".join(x for x in parts if x)


def compare(paths, fields):
    rows = []
    for path in paths:
        card, doc, source_sha256, verification = load_card(path)
        row = {"paper": doc.get("title") or Path(path).stem, "verification": verification,
               "source_sha256": source_sha256}
        for field in fields: row[field] = card_text(card.get(field))
        rows.append(row)
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="command", required=True)
    s = sub.add_parser("search"); s.add_argument("--index", required=True); s.add_argument("--query", required=True)
    s.add_argument("--kind"); s.add_argument("-k", type=int, default=8); s.add_argument("--json", action="store_true")
    s.add_argument("--include-unverified", action="store_true", help="also search partial/failed runs (explicitly labeled)")
    c = sub.add_parser("compare"); c.add_argument("notes", nargs="+"); c.add_argument("--fields", default="research_question,data_materials,methods,main_findings,conclusions,limitations")
    c.add_argument("--out-md"); c.add_argument("--out-csv")
    args = ap.parse_args(argv)
    if args.command == "search":
        rows = search(args.index, args.query, args.kind, args.k, args.include_unverified)
        if args.json: print(json.dumps(rows, ensure_ascii=False, indent=2)); return 0
        for r in rows:
            anchors = ", ".join(str(e.get("block")) for e in r.get("evidence") or [])
            print("%s | %s | %s | %s\n%s\n锚点：%s\n" % (
                r.get("score"), r.get("id"), r.get("kind"), r.get("term"), r.get("text"), anchors))
        if not rows: print("NO_MATCH")
        return 0
    fields = [x.strip() for x in args.fields.split(",") if x.strip()]
    rows = compare(args.notes, fields)
    headers = ["paper", "verification", "source_sha256"] + fields
    md = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    for row in rows: md.append("| " + " | ".join(str(row[h]).replace("|", "\\|").replace("\n", " ") for h in headers) + " |")
    text = "\n".join(md) + "\n"
    if args.out_md: Path(args.out_md).write_text(text, encoding="utf-8")
    else: print(text, end="")
    if args.out_csv:
        with open(args.out_csv, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=headers); w.writeheader(); w.writerows(rows)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
