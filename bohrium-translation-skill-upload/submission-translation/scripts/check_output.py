#!/usr/bin/env python3
"""Structural self-check for /app/output/result.json (translation task).

Usage:
    python3 check_output.py [path/to/result.json]

Checks (read-only, stdlib only):
  - JSON parses
  - case_id + status present; status uses the official enum
  - result carries a term_table and paragraph-aligned paragraphs
  - paragraphs have para_id + source_text + translation (no empty/missing)
  - claims present and traceable (source_id/location + evidence)
  - status == "partial" implies uncertainties non-empty
  - no leftover placeholder tokens in translation text

Exit 0 = pass, 1 = issues found.
"""
import json
import sys
from pathlib import Path

PLACEHOLDERS = ("TODO", "FIXME", "XXX", "lorem ipsum", "待补充", "占位", "placeholder")


def fail(msg):
    print(f"  [FAIL] {msg}")


def main(path):
    p = Path(path if path else "/app/output/result.json")
    if not p.exists():
        print(f"[FAIL] file not found: {p}")
        return 1
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        print(f"[FAIL] invalid JSON: {e}")
        return 1

    print(f"Checking {p} ...")
    errors = 0

    for k in ("case_id", "status"):
        if k not in data:
            fail(f"missing top-level field '{k}'")
            errors += 1

    status = data.get("status")
    if status not in ("answered", "partial", "insufficient_evidence", "input_error"):
        fail(f"status must be answered|partial|insufficient_evidence|input_error, got {status!r}")
        errors += 1

    result = data.get("result")
    if not isinstance(result, dict):
        fail("result is not an object")
        errors += 1
    else:
        term_table = result.get("term_table")
        if not isinstance(term_table, list) or not term_table:
            fail("result.term_table empty; terminology was not locked")
            errors += 1
        paragraphs = result.get("paragraphs")
        if not isinstance(paragraphs, list) or not paragraphs:
            fail("result.paragraphs empty; no paragraph-aligned translation produced")
            errors += 1
        else:
            ids = []
            for i, para in enumerate(paragraphs):
                if not isinstance(para, dict):
                    fail(f"paragraphs[{i}] not an object")
                    errors += 1
                    continue
                if not para.get("para_id"):
                    fail(f"paragraphs[{i}] missing para_id")
                    errors += 1
                else:
                    ids.append(para["para_id"])
                if not para.get("source_text"):
                    fail(f"paragraphs[{i}] missing source_text")
                    errors += 1
                if not para.get("translation"):
                    fail(f"paragraphs[{i}] missing translation (untranslated/empty)")
                    errors += 1
                tr = para.get("translation", "")
                low = (tr or "").lower()
                for tok in PLACEHOLDERS:
                    if tok.lower() in low:
                        fail(f"paragraphs[{i}] translation contains placeholder '{tok}'")
                        errors += 1
            if len(ids) != len(set(ids)):
                fail("duplicate para_id detected (paragraphs must be 1:1 with source)")
                errors += 1

    claims = data.get("claims")
    if not isinstance(claims, list) or not claims:
        fail("claims empty; key terms/numbers/relations are not traceable")
        errors += 1
    else:
        for i, c in enumerate(claims):
            if not isinstance(c, dict):
                fail(f"claims[{i}] not an object")
                errors += 1
                continue
            if not (c.get("source_id") or c.get("location") or c.get("page")):
                fail(f"claims[{i}] missing source_id/location")
                errors += 1

    if status == "partial":
        unc = data.get("uncertainties")
        if not isinstance(unc, list) or not unc:
            fail("status=partial but uncertainties empty; describe the remaining work")
            errors += 1

    print(f"{'PASS' if errors == 0 else 'FAIL'}: {errors} issue(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else None))
