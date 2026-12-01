#!/usr/bin/env python3
"""Fail-closed lint for source-grounded bilingual translation deliverables.

This is a deterministic checker, not a semantic proof of translation quality.
It intentionally reports suspect items for review instead of inventing fixes.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path

STATUSES = {"answered", "partial", "insufficient_evidence", "input_error"}
PARA_KEYS = ("paragraphs", "bilingual_paragraphs", "aligned_paragraphs", "translations", "segments", "bilingual_pairs")
ID_KEYS = ("para_id", "segment_id", "id")
SOURCE_KEYS = ("source_text", "original", "source", "src", "text", "en", "zh_source")
TARGET_KEYS = ("translation", "target_text", "translated_text", "target", "tgt", "zh", "en_translation")
TERM_KEYS = ("term_table", "glossary", "terminology", "terms")
PLACEHOLDERS = ("TODO", "FIXME", "XXX", "lorem ipsum", "待补充", "placeholder", "[untranslated]")
NUMBER_RE = re.compile(r"(?<![A-Za-z0-9_.])[-+]?(?:\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?|\.\d+)(?:[eE][-+]?\d+)?%?")
COMPARE_RE = re.compile(r"(<=|>=|≤|≥|<|>)\s*(" + NUMBER_RE.pattern + r")")
CITATION_RE = re.compile(r"\[\s*\d+(?:\s*[,;]\s*\d+|\s*[-–—]\s*\d+)*\s*\]")
MATH_RE = re.compile(r"(\$\$.+?\$\$|\$[^$\n]+?\$|\\\[.+?\\\]|\\\(.+?\\\))", re.S)
URL_RE = re.compile(r"https?://[^\s<>()\]]+|10\.\d{4,9}/[-._;()/:A-Za-z0-9]+", re.I)
UNIT_RE = re.compile(r"(?i)(?<![A-Za-z])(?:%|eV|meV|keV|GeV|nm|μm|µm|um|mm|cm|km|mg|kg|μg|µg|ug|mol|mmol|mM|μM|µM|uM|mPa|kPa|MPa|GPa|Pa|Hz|kHz|MHz|GHz|min|ms|h|K|°C|°F|mL|L|m|g|s)(?![A-Za-z])")
EN_NEG_RE = re.compile(r"\b(?:not|no|never|neither|nor|without|cannot|can't|couldn't|didn't|doesn't|don't|hardly|seldom|none)\b", re.I)
ZH_NEG_RE = re.compile(r"不|无|未|没|没有|并非|不能|不可|禁止|否认|缺乏|无关")
EN_CAUSE_RE = re.compile(r"\b(?:because|due to|although|though|however|thereby|thus|therefore|whereas|unless|except)\b", re.I)
ZH_CAUSE_RE = re.compile(r"因为|由于|尽管|虽然|然而|但是|从而|因此|所以|除非|除了|而")
EN_HEDGE_RE = re.compile(r"\b(?:may|might|could|suggest|approximately|about|around|at least|at most|only|solely)\b", re.I)
ZH_HEDGE_RE = re.compile(r"可能|也许|或许|提示|表明|约|大约|至少|至多|不超过|仅|只|仅仅")


def norm_text(value: object) -> str:
    text = unicodedata.normalize("NFC", str(value or ""))
    return re.sub(r"\s+", " ", text).strip()


def field(item: dict, keys: tuple[str, ...]) -> object:
    for key in keys:
        if key in item:
            return item[key]
    return None


def deep_values(obj: object, keys: tuple[str, ...]) -> list[tuple[str, object]]:
    found = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key in keys:
                found.append((key, value))
            found.extend(deep_values(value, keys))
    elif isinstance(obj, list):
        for value in obj:
            found.extend(deep_values(value, keys))
    return found


def find_paragraphs(data: dict) -> list[dict]:
    candidates = []
    for _, value in deep_values(data, PARA_KEYS):
        if isinstance(value, list) and (not value or isinstance(value[0], dict)):
            candidates.append(value)
    for value in candidates:
        if value and field(value[0], ID_KEYS) is not None and field(value[0], TARGET_KEYS) is not None:
            return value
    return candidates[0] if candidates else []


def find_terms(data: dict) -> list[dict]:
    for _, value in deep_values(data, TERM_KEYS):
        if isinstance(value, list) and (not value or isinstance(value[0], dict)):
            return value
    return []


def load_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def number_key(token: str) -> str:
    clean = token.replace(",", "").replace("−", "-").replace("–", "-").strip()
    percent = clean.endswith("%")
    if percent:
        clean = clean[:-1]
    try:
        value = Decimal(clean).normalize()
        text = str(value)
    except InvalidOperation:
        text = clean
    return text + ("%" if percent else "")


def numbers(text: str) -> Counter:
    return Counter(number_key(match.group(0)) for match in NUMBER_RE.finditer(text))


def comparisons(text: str) -> Counter:
    result = Counter()
    for match in COMPARE_RE.finditer(text):
        op = {"≤": "<=", "≥": ">=", "−": "-"}.get(match.group(1), match.group(1))
        result[(op, number_key(match.group(2)))] += 1
    return result


def units(text: str) -> Counter:
    normalized = text.replace("μ", "µ").replace("uM", "µM").replace("ug", "µg")
    return Counter(match.group(0).lower().replace("um", "µm") for match in UNIT_RE.finditer(normalized))


def citations(text: str) -> Counter:
    return Counter(re.sub(r"\s+", "", match.group(0)).replace("–", "-").replace("—", "-")
                   for match in CITATION_RE.finditer(text))


def math_spans(text: str) -> Counter:
    return Counter(re.sub(r"\s+", "", match.group(0)) for match in MATH_RE.finditer(text))


def urls(text: str) -> Counter:
    return Counter(match.group(0).rstrip(".,;。，；") for match in URL_RE.finditer(text))


def references(text: str) -> Counter:
    result = Counter()
    english = re.compile(r"\b(Eq(?:uation)?|Fig(?:ure)?|Table)\s*\.?\s*\(?\s*([0-9]+[A-Za-z]?)\s*\)?", re.I)
    chinese = re.compile(r"(式|图|表)\s*\(?\s*([0-9]+[A-Za-z]?)\s*\)?")
    for match in english.finditer(text):
        kind = match.group(1).lower()
        group = "eq" if kind.startswith("eq") else "fig" if kind.startswith("fig") else "table"
        result[(group, match.group(2).lower())] += 1
    for match in chinese.finditer(text):
        group = {"式": "eq", "图": "fig", "表": "table"}[match.group(1)]
        result[(group, match.group(2).lower())] += 1
    return result


def diff_counter(source: Counter, target: Counter) -> tuple[dict, dict]:
    missing = source - target
    added = target - source
    return ({str(k): v for k, v in missing.items()}, {str(k): v for k, v in added.items()})


def contract_fields(case: dict) -> list[str]:
    contract = case.get("output_contract")
    if not isinstance(contract, dict):
        return []
    if isinstance(contract.get("required"), list):
        return [str(x) for x in contract["required"]]
    if isinstance(contract.get("properties"), dict):
        return []
    metadata = {"description", "type", "$schema", "title", "additionalProperties"}
    return [key for key in contract if key not in metadata]


def validate_contract_types(case: dict, data: dict) -> list[str]:
    errors = []
    contract = case.get("output_contract", {})
    properties = contract.get("properties", {}) if isinstance(contract, dict) else {}
    type_map = {"object": dict, "array": list, "string": str, "number": (int, float), "integer": int, "boolean": bool}
    for key, schema in properties.items():
        if key not in data or not isinstance(schema, dict):
            continue
        expected = schema.get("type")
        if expected in type_map and not isinstance(data[key], type_map[expected]):
            errors.append(f"contract field {key!r} must be {expected}")
        if "enum" in schema and data[key] not in schema["enum"]:
            errors.append(f"contract field {key!r} outside enum {schema['enum']}")
        if "minLength" in schema and isinstance(data[key], str) and len(data[key]) < schema["minLength"]:
            errors.append(f"contract field {key!r} violates minLength")
        if "minimum" in schema and isinstance(data[key], (int, float)) and data[key] < schema["minimum"]:
            errors.append(f"contract field {key!r} violates minimum")
    return errors


def term_pairs(data: dict) -> list[dict]:
    pairs = []
    for item in find_terms(data):
        if not isinstance(item, dict):
            continue
        source = field(item, ("source_term", "term_en", "source", "term", "english"))
        target = field(item, ("translation", "term_zh", "target", "zh", "chinese"))
        aliases = item.get("aliases", [])
        target_aliases = item.get("target_aliases", [])
        pairs.append({"source": norm_text(source), "target": norm_text(target),
                      "aliases": [norm_text(x) for x in aliases] if isinstance(aliases, list) else [],
                      "target_aliases": [norm_text(x) for x in target_aliases] if isinstance(target_aliases, list) else []})
    return pairs


def contains(text: str, phrase: str) -> bool:
    if not phrase:
        return False
    if re.search(r"[\u4e00-\u9fff]", phrase):
        return phrase in text
    return re.search(r"(?<![A-Za-z0-9])" + re.escape(phrase) + r"(?![A-Za-z0-9])", text, re.I) is not None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--result", default=Path("/app/output/result.json"), type=Path)
    parser.add_argument("--segmented", default=Path("/app/work/segmented_doc.json"), type=Path)
    parser.add_argument("--case", default=Path("/input/case.json"), type=Path)
    parser.add_argument("--report", default=Path("/app/output/qa_report.json"), type=Path)
    parser.add_argument("--allow-partial", action="store_true")
    parser.add_argument("--strict", action="store_true", help="warnings also produce a nonzero exit")
    args = parser.parse_args()

    errors: list[dict] = []
    warnings: list[dict] = []

    def add(code: str, message: str, para_id: str = "", warning: bool = False) -> None:
        item = {"code": code, "para_id": para_id or None, "message": message}
        (warnings if warning else errors).append(item)

    try:
        data = load_json(args.result)
        segmented = load_json(args.segmented)
        case = load_json(args.case) if args.case.exists() else {}
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL: cannot read input JSON: {exc}")
        return 1
    if not isinstance(data, dict) or not isinstance(segmented, dict) or not isinstance(case, dict):
        print("FAIL: result, segmented document and case must be JSON objects")
        return 1

    expected = segmented.get("paragraphs", [])
    actual = find_paragraphs(data)
    status = data.get("status")
    if status not in STATUSES:
        add("status", f"invalid status {status!r}")
    expected_case_id = case.get("case_id", segmented.get("case_id"))
    if expected_case_id is not None and data.get("case_id") != expected_case_id:
        add("case_id", "case_id does not match case.json")
    for key in contract_fields(case):
        if key not in data:
            add("contract", f"missing output_contract field {key!r}")
    for message in validate_contract_types(case, data):
        add("contract", message)

    expected_ids = [str(p.get("para_id")) for p in expected if isinstance(p, dict)]
    actual_ids = [str(field(p, ID_KEYS)) for p in actual if isinstance(p, dict)]
    duplicates = sorted({x for x in actual_ids if actual_ids.count(x) > 1})
    if duplicates:
        add("paragraph_duplicates", f"duplicate IDs: {duplicates}")
    missing = [x for x in expected_ids if x not in actual_ids]
    extra = [x for x in actual_ids if x not in expected_ids]
    if missing:
        add("paragraph_missing", f"missing {len(missing)} source IDs: {missing[:20]}",
            warning=args.allow_partial and status == "partial")
    if extra:
        add("paragraph_extra", f"extra IDs not in source: {extra[:20]}")
    if not missing and not extra and actual_ids != expected_ids:
        add("paragraph_order", "paragraph IDs are out of source order")
    if not expected_ids:
        add("source_empty", "segmented source contains zero paragraphs")
    if not actual_ids and status in {"answered", "partial"}:
        add("translation_empty", "no translated paragraphs found")

    actual_by_id = {str(field(p, ID_KEYS)): p for p in actual if isinstance(p, dict)}
    expected_by_id = {str(p.get("para_id")): p for p in expected if isinstance(p, dict)}
    pairs = term_pairs(data)
    by_source: dict[str, set[str]] = {}
    for pair in pairs:
        if pair["source"] and pair["target"]:
            by_source.setdefault(pair["source"].casefold(), set()).add(pair["target"])
    for source, targets in by_source.items():
        if len(targets) > 1:
            add("glossary_conflict", f"one source term has multiple locked translations: {source} -> {sorted(targets)}")

    for para_id in expected_ids:
        source_para = expected_by_id[para_id]
        target_para = actual_by_id.get(para_id)
        if target_para is None:
            continue
        source_value = field(target_para, SOURCE_KEYS)
        source_text = norm_text(source_value)
        expected_text = norm_text(source_para.get("source_text"))
        target_text = norm_text(field(target_para, TARGET_KEYS))
        if source_value is None or not source_text:
            add("source_missing", "paragraph does not carry source text", para_id)
        elif source_text != expected_text:
            add("source_mismatch", "embedded source differs from segmented source; do not trust the alignment", para_id)
        if not target_text:
            add("translation_empty", "empty translation", para_id)
            continue
        if any(token.lower() in target_text.lower() for token in PLACEHOLDERS):
            add("placeholder", "placeholder remains in translation", para_id)
        if target_text == expected_text and re.search(r"[A-Za-z]{4}|[\u4e00-\u9fff]{4}", expected_text):
            if not (math_spans(expected_text) and not re.sub(r"[\W\d_]", "", expected_text).replace("Eq", "")):
                add("untranslated_copy", "translation is identical to natural-language source", para_id)

        for code, extractor in (("numbers", numbers), ("comparisons", comparisons), ("units", units),
                                ("citations", citations), ("math", math_spans), ("urls_doi", urls),
                                ("cross_references", references)):
            missing_items, added_items = diff_counter(extractor(expected_text), extractor(target_text))
            if missing_items or added_items:
                add(code, f"source/target mismatch; missing={missing_items}, added={added_items}", para_id)

        if EN_NEG_RE.search(expected_text) and not (ZH_NEG_RE.search(target_text) or EN_NEG_RE.search(target_text)):
            add("negation_missing", "source negation has no corresponding target negation cue", para_id)
        elif EN_NEG_RE.search(expected_text):
            add("negation_scope_review", "verify negation scope clause by clause; a cue match is not a semantic proof",
                para_id, warning=True)
        if EN_CAUSE_RE.search(expected_text) and not (ZH_CAUSE_RE.search(target_text) or EN_CAUSE_RE.search(target_text)):
            add("logic_relation_review", "possible causal/concessive/conditional relation loss", para_id, warning=True)
        if EN_HEDGE_RE.search(expected_text) and not (ZH_HEDGE_RE.search(target_text) or EN_HEDGE_RE.search(target_text)):
            add("modality_review", "possible hedge/quantifier loss or overstatement", para_id, warning=True)

        for pair in pairs:
            source_forms = [pair["source"]] + pair["aliases"]
            target_forms = [pair["target"]] + pair["target_aliases"]
            if any(contains(expected_text, x) for x in source_forms if x):
                if not pair["target"]:
                    add("term_unlocked", f"source term has no locked target: {pair['source']}", para_id)
                elif not any(contains(target_text, x) for x in target_forms if x):
                    add("term_missing", f"locked target absent for {pair['source']!r}", para_id)
            if pair["target"] and any(contains(expected_text, x) for x in target_forms if x):
                if not any(contains(target_text, x) for x in source_forms if x):
                    add("term_reverse_missing", f"locked source term absent for {pair['target']!r}", para_id)

    candidates = segmented.get("candidate_terms", [])
    if candidates and not pairs:
        add("glossary_empty", "source has candidate terms but no usable locked glossary")
    claims = data.get("claims")
    if status == "answered" and (not isinstance(claims, list) or not claims):
        add("claims_empty", "answered result needs traceable claims/evidence")
    elif isinstance(claims, list):
        for index, claim in enumerate(claims):
            if not isinstance(claim, dict) or not (claim.get("source_id") or claim.get("location") or claim.get("page")):
                add("claim_location", f"claim {index} lacks source_id/location/page")
    uncertainties = data.get("uncertainties", data.get("uncertainty"))
    if status == "partial" and not uncertainties:
        add("uncertainties", "partial status requires an explicit uncertainty/remaining-scope record")
    if status == "answered" and errors:
        add("answered_with_errors", "answered is forbidden until all hard errors are fixed")

    artifact_values = [value for _, value in deep_values(data, ("artifact", "bilingual_artifact")) if isinstance(value, str)]
    artifact_path = None
    for value in artifact_values:
        candidate = Path(value)
        if not candidate.is_absolute():
            candidate = args.result.parent / candidate
        if candidate.is_file():
            artifact_path = candidate
            break
    if artifact_path is None:
        for name in ("bilingual.md", "translation.md", "bilingual_translation.md"):
            candidate = args.result.parent / name
            if candidate.is_file():
                artifact_path = candidate
                break
    if artifact_path is None:
        add("artifact_missing", "no readable bilingual Markdown artifact referenced or found")
    else:
        artifact_text = artifact_path.read_text(encoding="utf-8")
        missing_in_artifact = [x for x in actual_ids if x not in artifact_text]
        if missing_in_artifact:
            add("artifact_alignment", f"paragraph IDs missing from artifact: {missing_in_artifact[:20]}")

    report = {
        "passed": not errors,
        "status": status,
        "counts": {"source_paragraphs": len(expected_ids), "translated_paragraphs": len(actual_ids),
                   "glossary_terms": len(pairs), "errors": len(errors), "warnings": len(warnings)},
        "coverage": {"missing": missing, "extra": extra, "duplicates": duplicates},
        "errors": errors,
        "warnings": warnings,
        "artifact": str(artifact_path) if artifact_path else None,
        "note": "Deterministic lint only; negation scope, reference resolution and semantic fidelity still require Agent review.",
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"passed": report["passed"], "errors": len(errors), "warnings": len(warnings),
                      "source_paragraphs": len(expected_ids), "translated_paragraphs": len(actual_ids),
                      "report": str(args.report)}, ensure_ascii=False))
    for item in errors[:40]:
        print(f"ERROR {item['code']} {item['para_id'] or ''}: {item['message']}")
    for item in warnings[:20]:
        print(f"WARN {item['code']} {item['para_id'] or ''}: {item['message']}")
    if errors:
        return 1
    return 2 if args.strict and warnings else 0


if __name__ == "__main__":
    sys.exit(main())
