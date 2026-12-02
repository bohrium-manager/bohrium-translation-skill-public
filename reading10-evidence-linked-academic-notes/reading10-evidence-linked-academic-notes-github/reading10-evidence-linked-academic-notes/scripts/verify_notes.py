#!/usr/bin/env python3
"""Validate structured notes against the parsed source, not against self-claims.

The validator binds source hash, section coverage, verbatim quotes, numeric values,
knowledge-point identities and output-contract coverage.  It never converts an
invalid note into success.  Exact quote matching is deliberately preferred over
an opaque confidence score.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import unicodedata
import difflib
from collections import Counter
from decimal import Decimal, InvalidOperation

SCHEMA = "evidence-linked-notes/2.0"
REQUIRED_CARD = ("research_question", "data_materials", "methods",
                 "main_findings", "conclusions", "limitations")
OPTIONAL_CARD = ("novelty", "preconditions", "contributions", "reported_metrics")
ALLOWED_STATUS = {"reported", "not_reported", "uncertain", "conflict"}
KP_TYPES = {"concept", "variable", "method", "result", "metric", "dataset",
            "limitation", "claim", "term", "assumption"}
PLACEHOLDER_RE = re.compile(r"\{\{|\}\}|\bTODO\b|待补充|<复制|<论文|<原文|<可|<术语|<方法|<一句话", re.I)
NUM_RE = re.compile(
    r"(?<![A-Za-z0-9_.])[-+]?(?:\d+(?:,\d{3})+(?:\.\d+)?|\d*\.\d+|\d+)"
    r"(?:[eE][-+]?\d+)?(?:\s*[×x]\s*10\s*\^?\s*[-+]?\d+)?\s*%?"
)
# Longest-first, case-sensitive SI units: MV and mV are not interchangeable.
UNIT_ALIASES = {
    "nm/min": "nm/min", "mV/nm": "mV/nm", "mV nm-1": "mV/nm", "mA/cm2": "mA/cm2",
    "mA cm-2": "mA/cm2", "cm2/C": "cm2/C", "cm²/C": "cm2/C", "cm^2/C": "cm2/C",
    "cm2": "cm2", "cm²": "cm2", "cm^2": "cm2", "mm2": "mm2", "m2": "m2",
    "volts": "V", "volt": "V", "V": "V", "mV": "mV", "MV": "MV", "kV": "kV",
    "watts": "W", "watt": "W", "W": "W", "mW": "mW", "MW": "MW", "kW": "kW",
    "Pa": "Pa", "kPa": "kPa", "MPa": "MPa", "GPa": "GPa", "Ω": "ohm", "ohm": "ohm",
    "°C": "degC", "K": "K", "Hz": "Hz", "kHz": "kHz", "MHz": "MHz", "GHz": "GHz",
    "eV": "eV", "keV": "keV", "MeV": "MeV", "GeV": "GeV",
    "mA": "mA", "MA": "MA", "A": "A", "ms": "ms", "µs": "us", "us": "us", "ns": "ns",
    "minutes": "min", "minute": "min", "min": "min", "hours": "h", "hour": "h", "hrs": "h", "h": "h", "s": "s",
    "days": "days", "day": "days", "天": "days", "日": "days", "小时": "h", "分钟": "min", "seconds": "s", "second": "s", "秒": "s", "层": "layers",
    "mm": "mm", "cm": "cm", "nm": "nm", "μm": "um", "µm": "um", "um": "um", "km": "km", "m": "m",
    "samples": "samples", "sample": "samples", "sites": "sites", "layers": "layers", "layer": "layers",
    "tasks": "tasks", "cycles": "cycles", "cycle": "cycles", "epochs": "epochs", "tokens": "tokens",
    "parameters": "parameters", "params": "parameters", "images": "images", "papers": "papers",
    "percentage": "percentage_points", "percent": "percentage_points", "points": "points", "point": "points",
}
_UNIT_WORDS = sorted(UNIT_ALIASES, key=len, reverse=True)
UNIT_STOPWORDS = {"on", "in", "for", "at", "with", "than", "and", "or", "of", "to", "from", "by", "is", "was", "were", "after", "over", "under", "versus", "vs"}
UNIT_RE = re.compile(r"^\s*(" + "|".join(re.escape(x) for x in _UNIT_WORDS) +
                     r"|[A-Za-zµμΩ°][A-Za-zµμΩ°/^0-9-]{0,20})(?=$|[^A-Za-z0-9])")
NUMBER_WORD_VALUES = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4,
                      "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
                      "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
                      "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
                      "eighteen": 18, "nineteen": 19, "twenty": 20}
NUMBER_WORD_RE = re.compile(r"\b(" + "|".join(NUMBER_WORD_VALUES) + r")\b", re.I)


def _reject_constant(value):
    raise ValueError("Non-finite JSON number is not allowed: %s" % value)


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f, parse_constant=_reject_constant)


def write_json(path, value):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = os.path.abspath(path) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write("\n")
    os.replace(tmp, path)


def norm(text):
    """Normalization for locating a verbatim quote across PDF line wrapping."""
    text = unicodedata.normalize("NFKC", str(text or ""))
    text = text.replace("-\n", "").replace("−", "-").replace("–", "-").replace("—", "-")
    return re.sub(r"\s+", " ", text).strip()


def canonical_term(text):
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", norm(text).lower())


def source_blocks(parsed):
    out = {}
    for page in parsed.get("pages", []):
        for b in page.get("blocks", []):
            bid = b.get("id")
            if bid:
                out[bid] = {
                    "id": bid, "page": page.get("page"), "text": b.get("text") or b.get("text_clean") or "",
                    "x": b.get("x"), "y": b.get("y"), "x2": b.get("x2"), "y2": b.get("y2"),
                    "kind": b.get("kind"), "column": b.get("column"),
                }
    return out


def section_ranges(parsed):
    """Return source-owned sections and their block ranges in reading order."""
    blocks = []
    for p in parsed.get("pages", []):
        for original in p.get("blocks", []):
            b = dict(original)
            b["page"] = p.get("page")
            blocks.append(b)
    pos = {b.get("id"): i for i, b in enumerate(blocks)}
    headings = []
    for s in (parsed.get("structure", {}).get("sections") or []):
        bid = s.get("block")
        if bid in pos:
            headings.append((pos[bid], s))
    headings.sort()
    boundaries = [i for i, b in enumerate(blocks)
                  if re.match(r"^\s*(references|bibliography|参考文献)\s*$", b.get("text") or b.get("text_clean") or "", re.I)]
    result = []
    for j, (start, s) in enumerate(headings):
        later = [x for x in boundaries if x > start]
        if j + 1 < len(headings): later.append(headings[j + 1][0])
        end = min(later) if later else len(blocks)
        body = [b for b in blocks[start + 1:end] if not b.get("is_header") and not b.get("is_footer")]
        title = str(s.get("title") or "")
        # Split number/title layouts otherwise make an empty parent look as if
        # it had body text consisting solely of its own title.
        if body and norm(body[0].get("text") or body[0].get("text_clean")) == norm(title):
            body = body[1:]
        if re.match(r"^(references|bibliography|acknowledg|参考文献|致谢)", title, re.I):
            continue
        number = str(s.get("number") or "")
        result.append({
            "section_id": s.get("block"), "number": number, "title": title,
            "level": number.strip(".").count(".") + 1 if number else 1,
            "page_start": s.get("page"), "page_end": body[-1].get("page") if body else s.get("page"),
            "block_ids": [b.get("id") for b in body if b.get("id")],
            "text": "\n".join(b.get("text") or b.get("text_clean") or "" for b in body),
        })
    if not result:
        # Honest degraded mode: physical-page units, never invented section titles.
        for p in parsed.get("pages", []):
            body = [b for b in p.get("blocks", []) if b.get("id") and not b.get("is_header") and not b.get("is_footer")]
            if not body:
                continue
            result.append({
                "section_id": body[0]["id"], "number": "", "title": "第 %s 页（章节未识别）" % p.get("page"),
                "level": 1, "page_start": p.get("page"), "page_end": p.get("page"),
                "block_ids": [b["id"] for b in body],
                "text": "\n".join(b.get("text") or b.get("text_clean") or "" for b in body),
            })
    return result


def evidence_list(value):
    """Accept the canonical evidence list and the older anchors+quote shorthand."""
    if not isinstance(value, dict):
        return []
    ev = value.get("evidence")
    if isinstance(ev, dict):
        ev = [ev]
    if isinstance(ev, list):
        return [e for e in ev if isinstance(e, dict)]
    anchors = value.get("anchors") or []
    if isinstance(anchors, str):
        anchors = [anchors]
    quote = value.get("quote") or ""
    return [{"block": a, "quote": quote} for a in anchors]


def expand_evidence_refs(notes):
    """Resolve optional evidence_registry references once, before all consumers."""
    registry = notes.get("evidence_registry") or {}
    if not isinstance(registry, dict): return notes

    def visit(value):
        if isinstance(value, dict):
            out = {k: visit(v) for k, v in value.items()}
            ev = out.get("evidence")
            if isinstance(ev, list):
                expanded = []
                for item in ev:
                    if isinstance(item, dict) and item.get("evidence_id") in registry:
                        expanded.append(dict(registry[item["evidence_id"]]))
                    else: expanded.append(item)
                out["evidence"] = expanded
            return out
        if isinstance(value, list): return [visit(x) for x in value]
        return value
    return visit(notes)


def statement_text(value):
    if isinstance(value, dict):
        return str(value.get("text") or value.get("value") or value.get("definition") or "")
    return str(value or "")


def nested_claim_texts(value, path="answer"):
    """Yield custom-contract prose without treating evidence metadata as claims."""
    metadata = {"evidence", "anchors", "quote", "block", "block_id", "page", "status", "reason", "id"}
    if isinstance(value, dict):
        for key, item in value.items():
            if key in metadata: continue
            yield from nested_claim_texts(item, path + "." + str(key))
    elif isinstance(value, list):
        for i, item in enumerate(value): yield from nested_claim_texts(item, "%s[%d]" % (path, i))
    elif isinstance(value, str):
        yield path, value
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        yield path, str(value)


def nonfinite_paths(value, path="$"):
    out = []
    if isinstance(value, float) and not math.isfinite(value):
        out.append(path)
    elif isinstance(value, dict):
        for key, item in value.items(): out.extend(nonfinite_paths(item, path + "." + str(key)))
    elif isinstance(value, list):
        for i, item in enumerate(value): out.extend(nonfinite_paths(item, "%s[%d]" % (path, i)))
    return out


def _numbers(text):
    """Extract values with percent/unit context; section numbering is not passed here."""
    ans = []
    original = unicodedata.normalize("NFKC", str(text or ""))
    for m in NUM_RE.finditer(original):
        prefix = original[max(0, m.start() - 48):m.start()]
        if re.search(r"(?:Table|Figure|Fig\.?|Section|§|表|图|第)\s*$", prefix, re.I):
            continue
        if (re.search(r"(?:在|见)\s*$", prefix) and re.fullmatch(r"\d+\.\d+", m.group(0).strip())
                and not re.match(r"\s*(?:days?|hours?|minutes?|seconds?|天|日|小时|分钟|秒)", original[m.end():], re.I)):
            continue
        raw = re.sub(r"\s+", "", m.group(0)).replace(",", "")
        percent = raw.endswith("%")
        core = raw[:-1] if percent else raw
        try:
            # Preserve scientific notation while comparing numerically.
            sci = re.match(r"^([-+]?(?:\d+(?:\.\d*)?|\.\d+))[×x]10\^?([-+]?\d+)$", core, re.I)
            if sci:
                val = Decimal(sci.group(1)) * (Decimal(10) ** int(sci.group(2)))
            else:
                val = Decimal(core)
        except (InvalidOperation, ValueError):
            continue
        tail = original[m.end():m.end() + 32]
        numeric_end = m.start() + len(m.group(0).rstrip())
        attached_k = numeric_end < len(original) and original[numeric_end] == "K"
        # Accept scientific typography such as "200-W sputtering" without
        # weakening the unit comparison itself.
        if re.match(r"^-\s*[A-Za-zµμΩ°]", tail): tail = tail[1:]
        mult = Decimal(1)
        mult_m = re.match(r"\s*(million|billion|万|亿)(?=$|[^A-Za-z0-9])", tail, re.I)
        if mult_m:
            mult = {"million": Decimal(1000000), "billion": Decimal(1000000000),
                    "万": Decimal(10000), "亿": Decimal(100000000)}[mult_m.group(1).lower()]
        else:
            # Compact scientific counts: 36M = 3600 万, 300K = 300,000.
            mult_m = re.match(r"([MB])(?=$|[^A-Za-z0-9])", tail)
            if mult_m: mult = Decimal(1000000) if mult_m.group(1) == "M" else Decimal(1000000000)
            elif attached_k and re.match(r"K(?=$|[^A-Za-z0-9])", tail):
                mult_m = re.match(r"K", tail); mult = Decimal(1000)
        val *= mult
        unit_tail = tail[mult_m.end():] if mult_m else tail
        um = UNIT_RE.match(unit_tail) if not percent else None
        unit_raw = norm(um.group(1)) if um else ""
        unit = UNIT_ALIASES.get(unit_raw, UNIT_ALIASES.get(unit_raw.replace(" ", ""), unit_raw))
        if unit in UNIT_STOPWORDS: unit = ""
        if not unit and not percent:
            prefix = original[max(0, m.start() - 48):m.start()]
            metric = re.search(r"(BLEU|F1|PPL|perplexity|accuracy|precision|recall)\s*(?:score|value|rate|分数)?\s*(?:of|is|=|为|达到|:)?\s*$", prefix, re.I)
            metric_name = None
            if metric: metric_name = metric.group(1).lower()
            else:
                # A single table-wide metric (for example the F1 header in a
                # parsing table) applies to its numeric cells. Ambiguous tables
                # with multiple metrics remain unit-neutral.
                found = {x.lower() for x in re.findall(r"\b(BLEU|F1|PPL|perplexity|accuracy|precision|recall)\b", original, re.I)}
                if len(found) == 1: metric_name = next(iter(found))
            if metric_name:
                unit = {"bleu": "BLEU", "f1": "F1", "ppl": "PPL"}.get(metric_name, metric_name)
        ans.append({"raw": m.group(0).strip(), "value": val, "percent": percent, "unit": unit})
    for m in NUMBER_WORD_RE.finditer(original):
        tail = original[m.end():m.end() + 32]
        um = UNIT_RE.match(tail)
        unit_raw = norm(um.group(1)) if um else ""
        unit = UNIT_ALIASES.get(unit_raw, UNIT_ALIASES.get(unit_raw.replace(" ", ""), unit_raw))
        if unit in UNIT_STOPWORDS: unit = ""
        ans.append({"raw": m.group(0), "value": Decimal(NUMBER_WORD_VALUES[m.group(1).lower()]),
                    "percent": False, "unit": unit})
    return ans


def numbers_supported(text, quotes, contexts=None):
    """Every quantitative claim must be supported by its own cited quotes."""
    expected = _numbers(text)
    if not expected:
        return []
    cited = []
    for q in quotes:
        cited.extend(_numbers(q))
    errors = []
    for n in expected:
        candidates = [c for c in cited if c["percent"] == n["percent"] and (
            c["value"] == n["value"] or (n["value"] != 0 and
            abs(c["value"] - n["value"]) <= max(abs(n["value"]) * Decimal("0.005"), Decimal("0.005"))))]
        if not candidates:
            derived_ok = False
            if re.search(r"percentage points?|百分点|percentage-point|difference|increase|improvement|提升|增加|差值", str(text), re.I):
                tolerance = max(abs(n["value"]) * Decimal("0.005"), Decimal("0.005"))
                for a in cited:
                    for b in cited:
                        if a is not b and abs(abs(a["value"] - b["value"]) - n["value"]) <= tolerance:
                            derived_ok = True; break
                    if derived_ok: break
            if derived_ok:
                continue
            errors.append("数值 %s 未在所引原文中出现" % n["raw"])
            continue
        if n["unit"] and not any(c["unit"] == n["unit"] for c in candidates):
            metric_context_ok = False
            if n["unit"] in {"BLEU", "F1", "PPL", "perplexity", "accuracy", "precision", "recall", "layers"}:
                for context in contexts or []:
                    if not re.search(r"\b" + re.escape(n["unit"]) + r"\b", str(context), re.I): continue
                    if any(abs(c["value"] - n["value"]) <= max(abs(n["value"]) * Decimal("0.005"), Decimal("0.005"))
                           for c in _numbers(context)):
                        metric_context_ok = True; break
            if not metric_context_ok:
                errors.append("数值 %s 的单位/量纲与所引原文不一致" % n["raw"])
    return errors


def contract_field_specs(case):
    """Normalize common output_contract shapes to {field_name: schema_spec}."""
    c = (case or {}).get("output_contract") or (case or {}).get("outputContract") or {}
    if isinstance(c, list):
        return {str(x.get("name") or x.get("key") or x.get("id")) if isinstance(x, dict) else str(x): (x if isinstance(x, dict) else {})
                for x in c if (x if isinstance(x, dict) else str(x).strip())}
    if not isinstance(c, dict):
        return {}
    if isinstance(c.get("properties"), dict):
        specs = dict(c["properties"])
        for name in c.get("required") or []:
            specs.setdefault(str(name), {})
        return specs
    if isinstance(c.get("fields"), list):
        return contract_field_specs({"output_contract": c["fields"]})
    reserved = {"type", "required", "additionalProperties", "$schema", "description"}
    return {k: v for k, v in c.items() if k not in reserved}


def contract_required_fields(case):
    """Return required fields while retaining optional properties in the output."""
    c = (case or {}).get("output_contract") or (case or {}).get("outputContract") or {}
    specs = contract_field_specs(case)
    if isinstance(c, dict) and isinstance(c.get("properties"), dict) and isinstance(c.get("required"), list):
        return set(c["required"])
    required = set()
    for name, spec in specs.items():
        if not isinstance(spec, dict) or spec.get("required", True) is not False:
            required.add(name)
    return required


def contract_auto_kind(field):
    name = field.lower().replace("-", "_")
    if name == "case_id": return "case_id"
    if name in ("paper_card", "card"): return "paper_card"
    if "research_question" in name or name in ("question", "objective", "goal"): return "research_question"
    if name in ("data", "datasets", "materials", "data_materials"): return "data_materials"
    if "method" in name or name == "approach": return "methods"
    if "finding" in name or name in ("results", "key_results"): return "main_findings"
    if "conclusion" in name: return "conclusions"
    if name == "limitations_of_notes": return "uncertainty"
    if "limitation" in name or name in ("limits", "scope"): return "limitations"
    if "assumption" in name or "precondition" in name or name == "conditions": return "preconditions"
    if "contribution" in name or "novelty" in name: return "contributions"
    if "section_summar" in name or name in ("sections", "section_notes"): return "section_notes"
    if name in ("outline", "structure", "skeleton"): return "outline"
    if "knowledge" in name or name in ("concepts", "terms", "definitions", "glossary"): return "knowledge_points"
    if "evidence" in name or "anchor" in name or "provenance" in name: return "evidence"
    if name in ("verification", "checks", "qa", "quality_report"): return "verification"
    if "human_review" in name or "review_items" in name: return "human_review"
    if "uncertain" in name or name == "limitations_of_notes": return "uncertainty"
    if "change" in name: return "change_records"
    if name == "sources": return "sources"
    if name == "status": return "status"
    if "summary" in name or "abstract" in name or "overview" in name or name == "tldr": return "summary"
    if name in ("notes", "structured_notes"): return "notes"
    if "deck" in name or "slide" in name or "ppt" in name: return "deck"
    if "preview" in name or "render" in name: return "previews"
    return None


def _empty(value):
    return value is None or value == "" or value == [] or value == {}


def _contract_text(value):
    if isinstance(value, dict) and value.get("status") == "not_reported":
        return "未报告：" + str(value.get("reason") or "已按笔记记录检索范围")
    return statement_text(value)


def _coerce_declared_shape(value, spec):
    """Conservative semantic projection; never invent or select a default enum."""
    typ = spec.get("type") if isinstance(spec, dict) else None
    if typ == "string" and isinstance(value, dict) and _contract_text(value):
        return _contract_text(value)
    if typ == "array":
        items = value if isinstance(value, list) else [value]
        item_type = (spec.get("items") or {}).get("type") if isinstance(spec.get("items"), dict) else None
        if item_type == "string":
            converted = [_contract_text(x) for x in items]
            if all(converted): return converted
        elif item_type in (None, "object") and isinstance(value, dict):
            return [value]
    return value


def declared_shape_errors(value, spec, path):
    """Validate the supported JSON-Schema subset recursively."""
    if not isinstance(spec, dict) or value is None:
        return []
    typ = spec.get("type")
    checks = {
        "string": lambda x: isinstance(x, str), "object": lambda x: isinstance(x, dict),
        "array": lambda x: isinstance(x, list), "boolean": lambda x: isinstance(x, bool),
        "number": lambda x: isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x),
        "integer": lambda x: isinstance(x, int) and not isinstance(x, bool),
    }
    errors = []
    if typ in checks and not checks[typ](value):
        return [{"code": "CONTRACT_SHAPE", "path": path,
                 "message": "声明类型为 %s，实际投影类型不匹配" % typ}]
    if typ == "array" and isinstance(spec.get("items"), dict):
        for i, item in enumerate(value): errors.extend(declared_shape_errors(item, spec["items"], "%s[%d]" % (path, i)))
    if typ == "object":
        props = spec.get("properties") or {}
        for req in spec.get("required") or []:
            if req not in value or _empty(value.get(req)):
                errors.append({"code": "CONTRACT_SHAPE", "path": path + "." + req, "message": "必需对象属性缺失"})
        for key, sub in props.items():
            if key in value: errors.extend(declared_shape_errors(value[key], sub, path + "." + key))
    return errors


def project_contract(notes, parsed, evidence_rows, report, artifacts, status):
    card = notes.get("paper_card") or {}
    doc = notes.get("doc") or {}
    sections = notes.get("section_notes") or []
    kps = notes.get("knowledge_points") or []
    src = parsed.get("source") or {}
    answers = notes.get("contract_answers") or {}
    values, missing = {}, []
    required = contract_required_fields(report.get("_case") or {})
    for field, spec in contract_field_specs(report.get("_case") or {}).items():
        kind = contract_auto_kind(field)
        # Known fields have one canonical source; custom answers cannot override
        # only the nested contract and contradict the top-level artifact.
        if kind is None and field in answers and not _empty(answers[field]):
            value = answers[field]
        elif kind == "case_id": value = notes.get("case_id")
        elif kind == "paper_card": value = card
        elif kind == "contributions": value = card.get("contributions") or card.get("novelty")
        elif kind in REQUIRED_CARD + OPTIONAL_CARD: value = card.get(kind)
        elif kind == "section_notes": value = sections
        elif kind == "outline": value = parsed.get("structure", {}).get("sections") or []
        elif kind == "knowledge_points": value = kps
        elif kind == "evidence": value = evidence_rows
        elif kind == "verification": value = {k: v for k, v in report.items() if not k.startswith("_")}
        elif kind == "human_review": value = report.get("human_review") or []
        elif kind == "uncertainty": value = notes.get("uncertainty") or []
        elif kind == "change_records": value = notes.get("change_records") or []
        elif kind == "sources": value = src
        elif kind == "status": value = status
        elif kind == "summary": value = doc.get("one_sentence") or ""
        elif kind == "notes": value = {"paper_card": card, "section_notes": sections, "knowledge_points": kps}
        elif kind == "deck": value = artifacts.get("deck") or {"status": "missing"}
        elif kind == "previews": value = artifacts.get("previews") or {"status": "missing"}
        else: value = None
        if isinstance(value, dict) and value.get("status") in ("missing", "failed", "unavailable", "pending"):
            if field in required: missing.append(field)
            values[field] = value
            continue
        value = _coerce_declared_shape(value, spec if isinstance(spec, dict) else {})
        if _empty(value):
            if field not in required:
                values[field] = None
                continue
            value = {"status": "missing", "reason": "该契约字段未由笔记或 contract_answers 提供"}
            if field in required: missing.append(field)
        values[field] = value
    return values, missing


def validate_notes(notes, parsed, case=None, artifacts=None):
    notes = expand_evidence_refs(notes)
    errors, warnings, anchors = [], [], []
    case = case or {}
    artifacts = artifacts or {}

    def err(code, path, message): errors.append({"code": code, "path": path, "message": message})
    def warn(code, path, message): warnings.append({"code": code, "path": path, "message": message})

    blocks = source_blocks(parsed)
    src_hash = (parsed.get("source") or {}).get("sha256")
    if not case or not case.get("case_id"):
        err("CASE_MISSING", "case", "case.json 缺失或缺少 case_id；契约不能 fail-open")
    if notes.get("schema") != SCHEMA:
        err("SCHEMA", "schema", "笔记 schema 必须为 %s" % SCHEMA)
    if not isinstance(src_hash, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", src_hash):
        err("SOURCE_HASH_MISSING", "source.sha256", "parsed.json 必须绑定当前 PDF 的 64 位 SHA-256")
    elif notes.get("source_sha256") != src_hash:
        err("SOURCE_HASH", "source_sha256", "笔记绑定的源文件哈希与当前 parsed.json 不一致")
    if case.get("case_id") and notes.get("case_id") != case.get("case_id"):
        err("CASE_ID", "case_id", "case_id 与 /input/case.json 不一致")
    for path in nonfinite_paths(notes): err("NONFINITE", path, "不允许 NaN 或 Infinity")
    unread_pages = [p.get("page") for p in parsed.get("pages", []) if p.get("no_text_layer")]
    if unread_pages:
        err("UNREAD_PAGES", "sources.unread_pages", "以下 PDF 页没有已读取文字层：%s" % unread_pages)

    def check_anchor(ev, path, allowed_blocks=None):
        bid = ev.get("block") or ev.get("block_id")
        quote = str(ev.get("quote") or "")
        row = {"path": path, "block": bid, "page": ev.get("page"), "quote": quote,
               "status": "unresolved", "x": None, "y": None, "x2": None, "y2": None}
        if not bid or bid not in blocks:
            err("ANCHOR_UNKNOWN", path, "锚点块不存在：%s" % bid)
            anchors.append(row); return
        b = blocks[bid]
        if ev.get("page") is not None and str(ev.get("page")) != str(b["page"]):
            err("ANCHOR_PAGE", path, "声明页码 %s 与真实块页码 %s 不一致" % (ev.get("page"), b["page"]))
        row.update({"page": b["page"], "x": b["x"], "y": b["y"], "x2": b["x2"], "y2": b["y2"]})
        if len(norm(quote)) < 12:
            if norm(quote) and norm(quote) in norm(b["text"]):
                warn("QUOTE_SHORT", path, "短引文已逐字匹配；请人工确认其语义覆盖")
                row["status"] = "exact"
                if allowed_blocks is not None and bid not in allowed_blocks:
                    row["scope"] = "outside_section"
                    err("SECTION_EVIDENCE_SCOPE", path, "引文块 %s 不属于当前章节范围" % bid)
                anchors.append(row); return
            err("QUOTE_SHORT", path, "引文为空或过短且无法逐字定位")
            anchors.append(row); return
        if norm(quote) in norm(b["text"]):
            row["status"] = "exact"
            if allowed_blocks is not None and bid not in allowed_blocks:
                row["scope"] = "outside_section"
                err("SECTION_EVIDENCE_SCOPE", path, "引文块 %s 不属于当前章节范围" % bid)
            anchors.append(row); return
        found = [x for x in blocks.values() if norm(quote) in norm(x["text"])]
        if found:
            row["status"] = "relocated"
            row["actual_block"] = found[0]["id"]
            row["actual_page"] = found[0]["page"]
            err("QUOTE_RELOCATED", path, "引文属于 %s（第 %s 页），不是声明的 %s；请修正锚点" % (
                found[0]["id"], found[0]["page"], bid))
        else:
            err("QUOTE_UNRESOLVED", path, "引文不是当前原文任何块的连续逐字片段")
        anchors.append(row)

    def check_statement(value, path, require=True, section_evidence=None, allowed_blocks=None):
        text = statement_text(value)
        status = value.get("status", "reported") if isinstance(value, dict) else "reported"
        if status not in ALLOWED_STATUS:
            err("STATUS", path + ".status", "非法字段状态：%s" % status)
        if status == "not_reported":
            reason = str(value.get("reason") or "") if isinstance(value, dict) else ""
            if len(norm(reason)) < 12:
                err("NOT_REPORTED_REASON", path, "not_reported 必须具体说明已检索章节/材料与未报告原因")
            else:
                warn("NOT_REPORTED_REVIEW", path, "未报告判断需人工核对其检索范围")
            return
        if _empty(text) or PLACEHOLDER_RE.search(text):
            if require: err("FIELD_EMPTY", path, "报告字段为空或仍含模板占位符")
            return
        ev = evidence_list(value) if isinstance(value, dict) else []
        if not ev:
            err("EVIDENCE_MISSING", path, "关键笔记缺少证据锚点")
        else:
            for j, e in enumerate(ev): check_anchor(e, "%s.evidence[%d]" % (path, j), allowed_blocks)
        quotes = [str(e.get("quote") or "") for e in ev]
        contexts = [blocks[e.get("block") or e.get("block_id")]["text"] for e in ev
                    if (e.get("block") or e.get("block_id")) in blocks]
        conditions = str(value.get("conditions") or "") if isinstance(value, dict) else ""
        for msg in numbers_supported(text + " " + conditions, quotes, contexts): err("NUMBER", path, msg)
        if status in ("uncertain", "conflict"):
            warn("FIELD_" + status.upper(), path, "该字段为 %s，需要人工复核" % status)

    doc = notes.get("doc") or {}
    if doc.get("one_sentence"):
        check_statement({"text": doc.get("one_sentence"), "status": "reported",
                         "evidence": doc.get("evidence") or []}, "doc.one_sentence")
    else:
        if "summary" in contract_required_fields(case):
            err("SUMMARY_MISSING", "doc.one_sentence", "原始契约要求的一句话总览缺失")
        else:
            warn("SUMMARY_MISSING", "doc.one_sentence", "一句话总览缺失；核心卡片与章节笔记仍可独立完成")

    card = notes.get("paper_card") or {}
    for field in REQUIRED_CARD + OPTIONAL_CARD:
        value = card.get(field)
        values = value if isinstance(value, list) else [value]
        if not values or value is None or (isinstance(value, list) and not value):
            if field in REQUIRED_CARD: err("CARD_REQUIRED", "paper_card." + field, "必需卡片字段缺失")
            continue
        for j, item in enumerate(values):
            check_statement(item, "paper_card.%s%s" % (field, ("[%d]" % j) if isinstance(value, list) else ""),
                            require=field in REQUIRED_CARD)

    findings = card.get("main_findings") or []
    finding_values = findings if isinstance(findings, list) else [findings]
    findings_text = " ".join(statement_text(x) for x in finding_values)
    full_text = "\n".join(b["text"] for b in blocks.values())
    rq = card.get("research_question") or {}
    if (isinstance(rq, dict) and rq.get("status") == "not_reported" and re.search(
            r"\bwe\s+(?:ask|investigate|examine|propose|aim|study|evaluate)\b|(?:本文|本研究).{0,12}(?:旨在|研究|探讨|考察)", full_text, re.I)):
        warn("NOT_REPORTED_CONTRADICTION", "paper_card.research_question",
             "原文存在研究问题/研究目的线索，需人工复核 not_reported")
    if (doc.get("paper_type") in ("empirical", "methods", "dataset") and
            re.search(r"\d+(?:\.\d+)?\s*%", full_text) and not _numbers(findings_text)):
        err("FINDING_NOT_QUANTITATIVE", "paper_card.main_findings",
            "原文含定量结果，但主要发现没有保留任何数值")
    limitation_values = card.get("limitations") if isinstance(card.get("limitations"), list) else [card.get("limitations")]
    if any(isinstance(x, dict) and x.get("status") == "not_reported" for x in limitation_values):
        cues = [b["id"] for b in blocks.values() if re.search(
            r"\b(limitations?|future work|remains? (?:unclear|limited)|further (?:work|research)|we did not)\b|局限|不足|未来工作",
            b["text"], re.I)]
        if cues:
            warn("LIMITATION_CUES", "paper_card.limitations",
                 "原文存在可能的局限/未来工作线索（%s），需人工确认 not_reported 是否成立" % ", ".join(cues[:6]))

    src_sections = section_ranges(parsed)
    src_by_id = {s["section_id"]: s for s in src_sections}
    # Top-level sections are mandatory; subsection detail is encouraged but not
    # allowed to consume the budget needed for the main argument.
    expected = [s["section_id"] for s in src_sections if bool(norm(s["text"])) and s.get("level", 1) == 1]
    expected_set = set(expected)
    actual_sections = notes.get("section_notes") or []
    by_id = {}
    order = []
    seen_section_text = []

    def check_reused_text(text, path):
        fingerprint = canonical_term(text)
        if len(fingerprint) < 10: return
        for old_fp, old_text, old_path in seen_section_text:
            ratio = difflib.SequenceMatcher(None, fingerprint, old_fp).ratio()
            if (fingerprint == old_fp or fingerprint in old_fp or old_fp in fingerprint or
                    (len(fingerprint) >= 20 and ratio >= 0.85)):
                warn("SECTION_BOILERPLATE", path, "与 %s 重复或近似重复；请人工确认是否缺少本节特有信息" % old_path)
                return
        seen_section_text.append((fingerprint, text, path))

    for i, sec in enumerate(actual_sections):
        sid = sec.get("section_id") or sec.get("block")
        path = "section_notes[%d]" % i
        if not sid or sid not in src_by_id:
            err("SECTION_UNKNOWN", path, "section_id 必须属于当前解析骨架的真实章节，不能登记正文块或伪章节")
            continue
        if sid in by_id: err("SECTION_DUPLICATE", path, "章节重复：%s" % sid)
        by_id[sid] = sec; order.append(sid)
        source_sec = src_by_id[sid]
        allowed = {sid} | set(source_sec.get("block_ids") or [])
        if sec.get("status") in ("omitted", "not_reported"):
            reason = str(sec.get("omission_reason") or sec.get("reason") or "")
            if len(norm(reason)) < 12:
                err("SECTION_OMISSION", path, "章节省略必须给出可核验的具体原因")
            if sid in expected_set:
                err("SECTION_OMITTED_SUBSTANTIVE", path, "该章节存在实质正文，不能标记为 omitted/not_reported")
            continue
        sec_ev = evidence_list(sec)
        if not sec_ev: err("SECTION_EVIDENCE", path, "章节总结缺少本节原文证据")
        for j, e in enumerate(sec_ev): check_anchor(e, "%s.evidence[%d]" % (path, j), allowed)
        substantive = False
        for key in ("purpose", "method", "methods", "results", "conclusion", "link"):
            text = str(sec.get(key) or "")
            if text:
                substantive = True
                if key not in ("purpose", "link"):
                    contexts = [blocks[e.get("block") or e.get("block_id")]["text"] for e in sec_ev
                                if (e.get("block") or e.get("block_id")) in blocks]
                    for msg in numbers_supported(text, [str(e.get("quote") or "") for e in sec_ev], contexts):
                        err("NUMBER", path + "." + key, msg)
                if PLACEHOLDER_RE.search(text): err("FIELD_EMPTY", path + "." + key, "仍含占位符")
                check_reused_text(text, path + "." + key)
        if sid in expected_set and not str(sec.get("purpose") or "").strip():
            err("SECTION_PURPOSE", path, "有正文的章节必须说明其局部目的")
        points = sec.get("key_points") or []
        if not substantive and not points: err("SECTION_HOLLOW", path, "章节笔记没有实质内容")
        if sid in expected_set and not points:
            warn("SECTION_KEY_POINTS", path, "建议补一个具体要点；目的/结果/结论已可构成有效章节笔记")
        for j, point in enumerate(points):
            check_statement(point if isinstance(point, dict) else {"text": str(point), "evidence": sec_ev},
                            "%s.key_points[%d]" % (path, j), section_evidence=sec_ev, allowed_blocks=allowed)
            check_reused_text(statement_text(point), "%s.key_points[%d]" % (path, j))
    for sid in expected:
        if sid not in by_id:
            sec = src_by_id[sid]
            err("SECTION_MISSING", "section_notes", "缺少章节 %s %s" % (sec["number"], sec["title"]))
    expected_order = [x for x in order if x in expected_set]
    if expected_order != [x for x in expected if x in by_id]:
        err("SECTION_ORDER", "section_notes", "章节笔记顺序与论文阅读顺序不一致")

    kps = notes.get("knowledge_points") or []
    if len(norm("\n".join(s["text"] for s in src_sections))) > 500 and len(kps) < 3:
        warn("KP_TOO_FEW", "knowledge_points", "可补高价值知识点；数量本身不影响核心阅读完成状态")
    names, kp_ids = {}, set()
    for i, kp in enumerate(kps):
        path = "knowledge_points[%d]" % i
        kid = kp.get("id")
        if not kid or kid in kp_ids: err("KP_ID", path + ".id", "知识点 id 缺失或重复")
        kp_ids.add(kid)
        if kp.get("type") not in KP_TYPES: err("KP_TYPE", path + ".type", "知识点类型非法")
        canonical = canonical_term(kp.get("term"))
        if not canonical: err("KP_TERM", path + ".term", "知识点术语为空")
        elif canonical in names: warn("KP_DUPLICATE", path + ".term", "与 %s 的标准术语重复，建议归并" % names[canonical])
        else: names[canonical] = kid
        check_statement(kp, path)
    alias_owner = {}
    for i, kp in enumerate(kps):
        for other in kp.get("related") or []:
            if other not in kp_ids: warn("KP_RELATED", "knowledge_points[%d].related" % i, "关联知识点不存在：%s" % other)
        for alias in kp.get("aliases") or []:
            canonical = canonical_term(alias)
            owner = names.get(canonical) or alias_owner.get(canonical)
            if owner and owner != kp.get("id"):
                warn("KP_ALIAS_CONFLICT", "knowledge_points[%d].aliases" % i,
                     "别名 %s 已属于 %s，建议归并" % (alias, owner))
            alias_owner[canonical] = kp.get("id")

    for field, answer in (notes.get("contract_answers") or {}).items():
        if contract_auto_kind(field) is not None:
            err("CONTRACT_OVERRIDE", "contract_answers." + field, "可自动映射的契约字段不得用自定义答案覆盖")
        items = answer if isinstance(answer, list) else [answer]
        for j, item in enumerate(items):
            if not isinstance(item, dict):
                err("CONTRACT_EVIDENCE", "contract_answers." + field,
                    "自定义契约答案必须使用 {text, evidence}；不得用无出处字符串充答")
            else:
                answer_path = "contract_answers.%s%s" % (field, ("[%d]" % j) if isinstance(answer, list) else "")
                check_statement(item, answer_path)
                answer_evidence = evidence_list(item)
                quotes = [str(e.get("quote") or "") for e in answer_evidence]
                contexts = [blocks[e.get("block") or e.get("block_id")]["text"] for e in answer_evidence
                            if (e.get("block") or e.get("block_id")) in blocks]
                for nested_path, nested_text in nested_claim_texts(item, answer_path):
                    for msg in numbers_supported(nested_text, quotes, contexts):
                        err("NUMBER", nested_path, msg)

    if artifacts.get("_require_deck") and not isinstance(artifacts.get("deck"), str):
        warn("ARTIFACT_DECK", "artifacts.deck", "可编辑 PPT 未生成；核心笔记与 result 已先行保存")
    if artifacts.get("_require_preview"):
        previews = artifacts.get("previews")
        if not isinstance(previews, list) or not previews or not isinstance(artifacts.get("preview_pdf"), str):
            warn("ARTIFACT_PREVIEW", "artifacts.previews", "预览不可用；不删除已验证的核心笔记")

    distinct = {a.get("block") for a in anchors if a.get("status") == "exact"}
    if expected and len(distinct) < min(3, len(expected)):
        warn("ANCHOR_DIVERSITY", "evidence", "证据较集中；请人工确认各一级章节均有本节证据")

    report = {
        "schema": "evidence-linked-notes/verification/2.0",
        "source_sha256": src_hash, "unread_pages": unread_pages,
        "errors": errors, "warnings": warnings, "anchors": anchors,
        "metrics": {
            "required_sections": len(expected), "covered_sections": len([x for x in expected if x in by_id]),
            "section_coverage": (len([x for x in expected if x in by_id]) / len(expected)) if expected else 0.0,
            "quotes": len(anchors), "quotes_exact": sum(a["status"] == "exact" for a in anchors),
            "quotes_relocated": sum(a["status"] == "relocated" for a in anchors),
            "quotes_unresolved": sum(a["status"] == "unresolved" for a in anchors),
            "knowledge_points": len(kps), "distinct_exact_blocks": len(distinct),
        },
        "human_review": [
            "逐字引文与数值核验不证明释义在语义上被原文蕴含；需复核论断主体、比较方向、否定和因果强度。",
            "图像像素、OCR 低置信字符与公式排版需按预览人工复核。",
            "检查公式缩放/梯度方向、模型变体超参数、同设置基线和摘要—正文—表格冲突；逐字匹配不能发现这些语义错误。",
            "未来工作只陈述原文计划与本文未报告内容，不推断作者当前的研发完成状态。",
        ],
        "_case": case,
    }
    status = "partial" if errors else "success"
    if not any(statement_text(card.get(f)) for f in REQUIRED_CARD): status = "unable"
    # Contract consumers may require verification.status themselves; expose a
    # preliminary status before projection, then replace it with the final one.
    report["status"] = "pass" if not errors else "fail"
    report["derived_run_status"] = status
    values, missing = project_contract(notes, parsed, anchors, report, artifacts, status)
    if missing:
        for f in sorted(set(missing)): err("CONTRACT_MISSING", "output_contract." + f, "原始 output_contract 必填字段没有实际回答")
        status = "partial" if status != "unable" else status
    for field, spec in contract_field_specs(case).items():
        for issue in declared_shape_errors(values.get(field), spec, "output_contract." + field):
            errors.append(issue)
    if errors and status == "success": status = "partial"
    for field in contract_field_specs(case):
        if field.lower() == "status" and field in values:
            values[field] = status
    report["contract_coverage"] = {"required": sorted(contract_required_fields(case)),
                                   "optional": sorted(set(contract_field_specs(case)) - contract_required_fields(case)),
                                   "missing": sorted(set(missing))}
    report["status"] = "pass" if not errors else "fail"
    report["derived_run_status"] = status
    for field, spec in contract_field_specs(case).items():
        if contract_auto_kind(field) == "verification":
            values[field] = _coerce_declared_shape({k: v for k, v in report.items() if not k.startswith("_")},
                                                   spec if isinstance(spec, dict) else {})
    return report, values


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--parsed", required=True)
    ap.add_argument("--notes", required=True)
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--out", required=True)
    ap.add_argument("--allow-partial", action="store_true", help="return 0 after writing an honest partial report")
    args = ap.parse_args(argv)
    parsed = load_json(args.parsed)
    notes = load_json(args.notes)
    case = load_json(args.case)
    report, _ = validate_notes(notes, parsed, case)
    write_json(args.out, report)
    m = report["metrics"]
    print("verification=%s sections=%s/%s quotes_exact=%s/%s errors=%d warnings=%d" % (
        report["status"], m["covered_sections"], m["required_sections"], m["quotes_exact"],
        m["quotes"], len(report["errors"]), len(report["warnings"])))
    return 0 if args.allow_partial or report["status"] == "pass" else 2


if __name__ == "__main__":
    raise SystemExit(main())
