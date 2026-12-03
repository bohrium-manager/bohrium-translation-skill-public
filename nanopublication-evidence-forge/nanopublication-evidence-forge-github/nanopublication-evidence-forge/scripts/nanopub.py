#!/usr/bin/env python3
"""Evidence-first, unsigned Nanopublication draft toolkit.

Commands: prepare, candidates, read, build, verify, selftest.
The agent reads and interprets the science; this program only indexes actual
sources, verifies anchors/quotes, assembles honest outputs and serializes drafts.
Python 3.10+ standard library is sufficient; PDF/OCR readers are optional.
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import hashlib
import html.parser
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from contract import initial_result, project_status, required_names, root_schema, verify_contract

VERSION = "3.0.0"
TEXT_SUFFIXES = {".txt", ".md", ".tex", ".csv", ".tsv", ".json", ".html", ".htm", ".xml"}
DOC_SUFFIXES = TEXT_SUFFIXES | {".pdf", ".docx"}
EXCLUDED_NAMES = {"case.json", "task.md", "result.json", "claims.json", "validation.json"}
EVIDENCE_TYPES = {"direct", "indirect", "direct_measurement", "author_claim", "cited_work", "inference"}
ORIGINS = {"this_work", "cited_work", "background"}
POLARITIES = {"positive", "negative", "neutral", "no_effect"}
MODALITIES = {"asserted", "hedged", "hypothesis"}
ROLES = {"support", "context", "counter", "reference"}
LEVELS = {"high", "medium", "low", "unverified"}

# The relation label remains authoritative in JSON. These mappings are only for
# unsigned RDF drafts; unknown/more precise relations stay in the local namespace.
PREDICATES = {
    "increases": "http://purl.obolibrary.org/obo/RO_0002213",
    "decreases": "http://purl.obolibrary.org/obo/RO_0002212",
    "causes": "http://purl.obolibrary.org/obo/RO_0002410",
    "activates": "http://purl.obolibrary.org/obo/RO_0002406",
    "inhibits": "http://purl.obolibrary.org/obo/RO_0002408",
    "regulates": "http://purl.obolibrary.org/obo/RO_0002211",
    "binds": "http://purl.obolibrary.org/obo/RO_0002436",
    "binds_to": "http://purl.obolibrary.org/obo/RO_0002436",
    "interacts_with": "http://purl.obolibrary.org/obo/RO_0002434",
    "converts_to": "http://purl.obolibrary.org/obo/RO_0002234",
    "located_in": "http://purl.obolibrary.org/obo/RO_0001025",
    "part_of": "http://purl.obolibrary.org/obo/BFO_0000050",
    "contains": "http://purl.obolibrary.org/obo/BFO_0000051",
    "associated_with": "https://biolink.github.io/biolink-model/docs/associated_with.html",
    "correlates_with": "http://semanticscience.org/resource/SIO_001403",
    "measures": "http://semanticscience.org/resource/SIO_000215",
    "has_value": "http://semanticscience.org/resource/SIO_000300",
    "has_property": "http://semanticscience.org/resource/SIO_000008",
    "outperforms": "https://biolink.github.io/biolink-model/docs/has_superior_performance_to.html",
    "underperforms": "https://biolink.github.io/biolink-model/docs/has_inferior_performance_to.html",
    "supports": "http://purl.org/spar/cito/supports",
    "contradicts": "http://purl.org/spar/cito/disagreesWith",
    "uses": "https://w3id.org/np-draft/predicate/uses",
    "requires": "https://w3id.org/np-draft/predicate/requires",
    "predicts": "https://w3id.org/np-draft/predicate/predicts",
    "reports": "https://w3id.org/np-draft/predicate/reports",
    "reports_value": "https://w3id.org/np-draft/predicate/reports_value",
    "is_a": "http://www.w3.org/1999/02/22-rdf-syntax-ns#type",
    "derived_from": "http://www.w3.org/ns/prov#wasDerivedFrom",
    "differs_from": "http://semanticscience.org/resource/SIO_000735",
    "equals": "http://www.w3.org/2002/07/owl#sameAs",
    "improves": "https://w3id.org/np-draft/predicate/improves",
    "impairs": "https://w3id.org/np-draft/predicate/impairs",
    "achieves": "https://w3id.org/np-draft/predicate/achieves",
    "characterizes": "https://w3id.org/np-draft/predicate/characterizes",
    "evaluated_on": "https://w3id.org/np-draft/predicate/evaluated_on",
    "trained_on": "https://w3id.org/np-draft/predicate/trained_on",
    "produces": "https://w3id.org/np-draft/predicate/produces",
    "other": "https://w3id.org/np-draft/predicate/other",
}


def utcnow() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def digest_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def digest_obj(obj: Any) -> str:
    return digest_bytes(json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode())


def _reject_constant(value: str) -> None:
    raise ValueError(f"Non-standard JSON constant {value} is forbidden")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"), parse_constant=_reject_constant)


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False, allow_nan=False) + "\n" for r in rows), encoding="utf-8")


def normalize_text(text: str) -> str:
    """Normalized comparison only; stored evidence remains the exact input text."""
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"([A-Za-z])[-\u00ad]\s*\n\s*([a-z])", r"\1\2", text)
    text = text.translate(str.maketrans({
        "–": "-", "—": "-", "−": "-", "‑": "-", "α": "alpha", "β": "beta",
        "γ": "gamma", "μ": "mu", "µ": "mu", "“": '"', "”": '"', "’": "'",
    }))
    return re.sub(r"\s+", " ", text).strip().casefold()


def evidence_normalize(text: str) -> str:
    """Conservative evidence comparison: preserve case, symbols, numbers and negation."""
    text = re.sub(r"([A-Za-z])-\s*\r?\n\s*([A-Za-z])", r"\1\2", text)
    return re.sub(r"\s+", " ", text).strip()


def quote_in_unit(quote: str, unit_text: str) -> tuple[bool, str]:
    if quote in unit_text:
        return True, "exact"
    nq, nu = evidence_normalize(quote), evidence_normalize(unit_text)
    if nq and nq in nu:
        return True, "normalized_whitespace_or_line_hyphenation"
    return False, "not_found"


class TextHTML(html.parser.HTMLParser):
    def __init__(self) -> None:
        super().__init__(); self.parts: list[str] = []
    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def ocr_pdf(path: Path, pages: list[dict[str, Any]], limit: int, force: bool = False) -> list[str]:
    warnings: list[str] = []
    ppm, tess = shutil.which("pdftoppm"), shutil.which("tesseract")
    if not ppm or not tess:
        return ["No usable PDF text layer and pdftoppm/tesseract OCR is unavailable."]
    langs = ["eng"]
    try:
        listed = subprocess.run([tess, "--list-langs"], capture_output=True, text=True, timeout=20)
        if "chi_sim" in listed.stdout:
            langs = ["eng+chi_sim", "eng"]
    except Exception:
        pass
    count = 0
    with tempfile.TemporaryDirectory(prefix="np-ocr-") as td:
        for page in pages:
            if not force and len(page["text"].strip()) >= 32:
                continue
            if count >= limit:
                warnings.append(f"OCR allowance exhausted at page {page['page']}; remaining pages need manual review.")
                continue
            count += 1
            prefix = Path(td) / f"page-{page['page']}"
            try:
                subprocess.run([ppm, "-f", str(page["page"]), "-l", str(page["page"]), "-r", "180",
                                "-png", "-singlefile", str(path), str(prefix)],
                               check=True, capture_output=True, timeout=90)
                image = prefix.with_suffix(".png")
                last = None
                for lang in langs:
                    proc = subprocess.run([tess, str(image), "stdout", "-l", lang],
                                          capture_output=True, text=True, timeout=90)
                    if proc.returncode == 0 and proc.stdout.strip():
                        page["text"] = proc.stdout
                        page["extraction"] = "ocr"
                        break
                    last = proc.stderr.strip()
                if page["extraction"] != "ocr":
                    warnings.append(f"OCR failed for page {page['page']}: {last or 'empty result'}")
            except Exception as exc:
                warnings.append(f"OCR failed for page {page['page']}: {exc}")
    return warnings


def read_pdf(path: Path, ocr: str, ocr_limit: int) -> tuple[list[dict[str, Any]], str, list[str]]:
    pages: list[dict[str, Any]] = []
    backend = ""
    try:
        import fitz  # type: ignore
        with fitz.open(str(path)) as doc:
            for i, page in enumerate(doc):
                pages.append({"page": i + 1, "text": page.get_text("text"), "extraction": "text"})
        backend = "pymupdf"
    except Exception:
        tool = shutil.which("pdftotext")
        if not tool:
            raise ValueError("No PDF reader: install pymupdf or provide pdftotext")
        proc = subprocess.run([tool, "-layout", "-enc", "UTF-8", str(path), "-"],
                              capture_output=True, text=True, timeout=180)
        if proc.returncode:
            raise ValueError(f"pdftotext failed: {proc.stderr.strip()[:300]}")
        chunks = proc.stdout.split("\f")
        if chunks and not chunks[-1].strip():
            chunks.pop()
        pages = [{"page": i + 1, "text": text, "extraction": "text"} for i, text in enumerate(chunks)]
        backend = "poppler-pdftotext"
    warnings: list[str] = []
    if ocr == "force" or (ocr == "auto" and any(len(p["text"].strip()) < 32 for p in pages)):
        warnings.extend(ocr_pdf(path, pages, ocr_limit, force=(ocr == "force")))
    for page in pages:
        if not page["text"].strip():
            warnings.append(f"Page {page['page']} has no verified text layer; do not infer its content.")
    return pages, backend + ("+ocr" if any(p["extraction"] == "ocr" for p in pages) else ""), warnings


def read_source(path: Path, ocr: str = "auto", ocr_limit: int = 6) -> tuple[list[dict[str, Any]], str, list[str]]:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return read_pdf(path, ocr, ocr_limit)
    if suffix == ".docx":
        with zipfile.ZipFile(path) as zf:
            root = ElementTree.fromstring(zf.read("word/document.xml"))
        paragraphs = []
        for para in root.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p"):
            paragraphs.append("".join(node.text or "" for node in para.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t")))
        return [{"page": None, "text": "\n\n".join(paragraphs), "extraction": "text"}], "docx-xml", []
    raw = path.read_bytes()
    if b"\x00" in raw[:4096]:
        raise ValueError("Binary or unsupported non-UTF-8 input")
    try:
        text = raw.decode("utf-8-sig", errors="strict")
    except UnicodeDecodeError as exc:
        raise ValueError(f"Input is not valid UTF-8 text: {exc}") from exc
    if suffix in {".html", ".htm"}:
        parser = TextHTML(); parser.feed(text); text = "\n".join(parser.parts)
    elif suffix == ".json":
        try:
            obj = json.loads(text)
            lines: list[str] = []
            def walk(value: Any, pointer: str = "") -> None:
                if isinstance(value, dict):
                    for key, child in value.items(): walk(child, pointer + "/" + str(key))
                elif isinstance(value, list):
                    for i, child in enumerate(value): walk(child, pointer + "/" + str(i))
                elif isinstance(value, str) and value.strip():
                    lines.append(f"{pointer}\n{value}")
                elif value is not None:
                    lines.append(f"{pointer}: {value}")
            walk(obj); text = "\n\n".join(lines)
        except json.JSONDecodeError:
            pass
    return [{"page": None, "text": text, "extraction": "text"}], "utf8-text", []


def discover_sources(input_path: Path, case_path: Path, case: dict[str, Any]) -> list[tuple[str, Path | None, str]]:
    """Return (logical name, path, inline text) tuples, excluding case/answer artifacts."""
    candidates: list[Path] = []
    if input_path.is_file():
        candidates = [input_path]
    elif input_path.is_dir():
        for path in sorted(input_path.rglob("*")):
            if not path.is_file() or path.name in EXCLUDED_NAMES or path.suffix.lower() not in DOC_SUFFIXES:
                continue
            if any(part in {".git", "output", "outputs", "work", "skills"} for part in path.parts):
                continue
            candidates.append(path)
    result = [(p.name, p, "") for p in candidates if p.resolve() != case_path.resolve()]
    if result:
        return result
    # Explicit textual material in the case is allowed; labels/metadata alone are not evidence.
    chunks = []
    for key in ("paper_text", "full_text", "passage", "passages", "content", "abstract"):
        value = case.get(key)
        if isinstance(value, str) and value.strip():
            chunks.append(f"[{key}]\n{value}")
        elif isinstance(value, list):
            chunks.extend(f"[{key}[{i}]]\n{x}" for i, x in enumerate(value) if isinstance(x, str) and x.strip())
    if chunks:
        result.append(("case-inline-material", None, "\n\n".join(chunks)))
    return result


HEADING = re.compile(r"^(?:\d+(?:\.\d+)*[. ]+)?(abstract|introduction|background|methods?|materials?|results?|discussion|conclusions?|limitations?|references|supplement(?:ary)?)\b", re.I)


def split_sentences(text: str) -> list[str]:
    if len(text) <= 700:
        return [text]
    parts = re.split(r"(?<=[.!?。！？；;])\s+(?=[A-Z0-9\u4e00-\u9fff(\"'])", text)
    return [p for p in parts if p.strip()] or [text]


def make_units(source_id: str, pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    units: list[dict[str, Any]] = []
    serial = 0
    for page_info in pages:
        section = "unsectioned"
        paragraph = 0
        for block in re.split(r"\n\s*\n", page_info["text"]):
            block = block.strip()
            if not block:
                continue
            first = block.splitlines()[0].strip()
            if len(block) <= 160 and HEADING.match(first):
                section = first[:160]
            paragraph += 1
            for piece in split_sentences(block):
                serial += 1
                text = piece.strip()
                units.append({
                    "anchor": f"{source_id}-U{serial:04d}", "source_id": source_id,
                    "page": page_info["page"], "section": section, "paragraph": paragraph,
                    "kind": "heading" if HEADING.match(text) else "text",
                    "text": text, "text_sha256": digest_bytes(text.encode()),
                    "extraction": page_info["extraction"],
                })
    return units


def case_brief(case: dict[str, Any]) -> dict[str, Any]:
    return {"case_id": case.get("case_id"), "output_contract": case.get("output_contract")}


def prepare(args: argparse.Namespace) -> dict[str, Any]:
    case_path = Path(args.case).resolve()
    case = read_json(case_path)
    work, out = Path(args.work), Path(args.out)
    work.mkdir(parents=True, exist_ok=True); out.mkdir(parents=True, exist_ok=True)
    sources, all_units, warnings = [], [], []
    input_path = Path(args.input).resolve()
    if not input_path.exists():
        warnings.append(f"Input path does not exist: {input_path}")
    discovered = discover_sources(input_path, case_path, case)
    if not discovered:
        warnings.append("No readable research material was found; task labels alone are not evidence.")
    for i, (name, path, inline) in enumerate(discovered, 1):
        sid = f"S{i}"
        try:
            if path is None:
                pages = [{"page": None, "text": inline, "extraction": "text"}]
                raw = inline.encode(); backend = "case-inline"; warns = []
                display_path = "case.json explicit text fields"
            else:
                raw = path.read_bytes()
                pages, backend, warns = read_source(path, args.ocr, args.ocr_limit)
                display_path = str(path)
            source_units = make_units(sid, pages)
            all_units.extend(source_units)
            sources.append({
                "source_id": sid, "name": name, "path": display_path,
                "sha256": digest_bytes(raw), "parser": backend,
                "pages": len(pages), "units": len(source_units), "warnings": warns,
                "metadata": {k: None for k in ("title", "authors", "year", "doi", "arxiv_id", "version", "venue", "url")},
            })
            warnings.extend(f"{sid}: {w}" for w in warns)
        except Exception as exc:
            sources.append({"source_id": sid, "name": name, "path": str(path or "inline"),
                            "sha256": None, "parser": "failed", "pages": 0, "units": 0,
                            "warnings": [str(exc)], "metadata": {}})
            warnings.append(f"{sid}: {exc}")
    write_jsonl(work / "units.jsonl", all_units)
    snap = {
        "skill_version": VERSION, "snapshot_id": "", "created_at": utcnow(),
        "case": case_brief(case), "sources": sources, "warnings": warnings,
    }
    snap["snapshot_id"] = digest_obj({"case": case, "sources": [{"sha256": s["sha256"], "path": s["path"]} for s in sources], "version": VERSION})
    write_json(work / "snapshot.json", snap)
    uncertainty = [{"item": "coverage", "reason": "No claims have been reviewed yet.", "searched": []}]
    uncertainty += [{"item": "source", "reason": w, "searched": []} for w in warnings]
    initial_status = "partial" if all_units else "unable_to_determine"
    base = {
        "case_id": case.get("case_id"), "status": initial_status,
        "status_reason": "prepared; awaiting claim review" if all_units else "no readable evidence units",
        "summary": f"Indexed {len(sources)} sources and {len(all_units)} evidence units; no scientific claims accepted yet.",
        "sources": sources, "assertions": [], "nanopublications": [], "evidence": [],
        "uncertainty": uncertainty, "missing": [], "coverage": {"complete": False, "scope": "", "gaps": ["claim review pending"]},
        "change_records": [{"step": "prepare", "action": "indexed actual input sources", "at": snap["created_at"]}],
        "rejected_claims": [], "skill_version": VERSION,
    }
    early = initial_result(case, base)
    write_json(out / "result.json", contract_project(case, early, {}))
    return {"snapshot_id": snap["snapshot_id"], "sources": len(sources), "units": len(all_units),
            "warnings": len(warnings), "work": str(work), "result": str(out / "result.json")}


def load_units(work: Path) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    snap = read_json(work / "snapshot.json")
    units = {}
    for line in (work / "units.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            unit = json.loads(line, parse_constant=_reject_constant); units[unit["anchor"]] = unit
    return snap, units


def candidates(args: argparse.Namespace) -> list[dict[str, Any]]:
    _, units = load_units(Path(args.work))
    terms = [normalize_text(x) for x in args.terms]
    rows = []
    for u in units.values():
        if args.source and u["source_id"] != args.source: continue
        if args.page is not None and u["page"] != args.page: continue
        if args.section and args.section.casefold() not in u["section"].casefold(): continue
        text_n = normalize_text(u["text"])
        if terms and not all(t in text_n for t in terms): continue
        score = 0
        if re.search(r"result|conclusion|finding|discussion", u["section"], re.I): score += 3
        score += len(re.findall(r"\b(?:show|demonstrate|achieve|significant|increase|decrease|improve|outperform|cause|associate|report|observe|found)\w*", u["text"], re.I))
        score += len(re.findall(r"发现|表明|证明|显著|提高|降低|改善|优于|导致|相关|结果", u["text"]))
        if re.search(r"\d", u["text"]): score += 1
        rows.append((score, u))
    rows.sort(key=lambda x: (-x[0], x[1]["anchor"]))
    return [{"score": score, **u} for score, u in rows[args.skip:args.skip + args.limit]]


def entity(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        label = value.get("label", value.get("name", value.get("value")))
        if isinstance(label, (str, int, float)) and not isinstance(label, bool):
            label = str(label)
        else:
            label = None
        return {"label": label, "name": label, "type": value.get("type"),
                "identifier": value.get("identifier"), "value": value.get("value"), "unit": value.get("unit")}
    label = str(value) if isinstance(value, (str, int, float)) and not isinstance(value, bool) else None
    return {"label": label, "name": label, "type": None, "identifier": None, "value": value, "unit": None}


def metadata_value_grounded(value: Any, quote: str) -> bool:
    if isinstance(value, list):
        return all(metadata_value_grounded(item, quote) for item in value)
    if not isinstance(value, (str, int, float)) or isinstance(value, bool):
        return False
    needle = evidence_normalize(str(value))
    return bool(needle) and needle in evidence_normalize(quote)


def source_metadata(draft: dict[str, Any], snap: dict[str, Any], units: dict[str, dict[str, Any]], errors: list[str]) -> list[dict[str, Any]]:
    by_id = {s["source_id"]: dict(s) for s in snap["sources"]}
    proposals = draft.get("sources", [])
    if not isinstance(proposals, list):
        errors.append("draft sources must be an array"); return list(by_id.values())
    for proposal in proposals:
        if not isinstance(proposal, dict):
            errors.append("metadata source proposal must be an object"); continue
        sid = proposal.get("source_id")
        if sid not in by_id:
            errors.append(f"metadata source {sid!r} not in snapshot"); continue
        fields = proposal.get("fields", {})
        if not isinstance(fields, dict):
            errors.append(f"{sid}: metadata fields must be an object"); continue
        metadata = by_id[sid].setdefault("metadata", {})
        for field, item in fields.items():
            if not isinstance(item, dict):
                errors.append(f"{sid}.{field}: metadata needs value and evidence anchor"); continue
            anchor = item.get("anchor")
            if anchor not in units or units[anchor]["source_id"] != sid:
                errors.append(f"{sid}.{field}: invalid metadata anchor {anchor!r}"); continue
            quote = item.get("quote", units[anchor]["text"])
            if not isinstance(quote, str) or not quote.strip():
                errors.append(f"{sid}.{field}: metadata quote must be a nonempty string"); continue
            ok, _ = quote_in_unit(quote, units[anchor]["text"])
            if not ok:
                errors.append(f"{sid}.{field}: metadata quote is not in {anchor}"); continue
            value = item.get("value")
            if not metadata_value_grounded(value, quote):
                errors.append(f"{sid}.{field}: metadata value is not grounded by its quote"); continue
            metadata[field] = {"value": value, "anchor": anchor, "quote": quote,
                               "verification": "value_and_quote_anchored"}
    return list(by_id.values())


def unresolved_record(claim: dict[str, Any], units: dict[str, dict[str, Any]]) -> dict[str, Any]:
    return {
        "key": claim.get("key"), "status": claim.get("status"),
        "statement": claim.get("statement"), "reason": claim.get("reason"),
        "searched": claim.get("searched", []),
    }


def build_claims(draft: dict[str, Any], snap: dict[str, Any], units: dict[str, dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    unresolved: list[dict[str, Any]] = []
    changes: list[str] = []
    seen_keys: set[str] = set()
    signatures: dict[str, int] = {}
    for idx, claim in enumerate(draft.get("claims", []), 1):
        if not isinstance(claim, dict):
            rejected.append({"key": f"index_{idx}", "errors": ["claim must be a JSON object"]})
            continue
        key = str(claim.get("key") or f"c{idx:03d}")
        errors: list[str] = []
        warnings: list[str] = []
        if key in seen_keys:
            rejected.append({"key": key, "errors": ["duplicate claim key"]}); continue
        seen_keys.add(key)
        cstatus = claim.get("status", "reported")
        if cstatus != "reported":
            if not isinstance(cstatus, str) or cstatus not in {"not_reported", "unclear", "conflict", "unsupported"}:
                errors.append(f"invalid claim status {cstatus!r}")
            if not isinstance(claim.get("reason"), str) or not claim.get("reason"):
                errors.append("unresolved claims require a reason")
            if not isinstance(claim.get("searched"), list) or not claim.get("searched"):
                errors.append("unresolved claims require searched locations")
            unresolved.append(unresolved_record(claim, units))
            if errors:
                rejected.append({"key": key, "errors": errors})
            continue
        raw_statement = claim.get("statement")
        statement = raw_statement.strip() if isinstance(raw_statement, str) else ""
        subject, object_ = entity(claim.get("subject")), entity(claim.get("object"))
        predicate = claim.get("predicate", claim.get("relation"))
        if not statement or not subject.get("label") or not object_.get("label") or not predicate:
            errors.append("reported claim requires statement, subject, predicate and object")
        if not isinstance(predicate, str):
            errors.append("predicate must be a string"); predicate = ""
        elif predicate not in PREDICATES:
            errors.append(f"uncontrolled predicate {predicate!r}; use the vocabulary or other + relation_label")
        relation_label = claim.get("relation_label")
        if predicate == "other" and (not isinstance(relation_label, str) or not relation_label.strip()):
            errors.append("predicate=other requires a nonempty relation_label")
        if len(statement) > 400 or re.search(r"\b(?:and also|moreover|furthermore|whereas|in addition)\b|[；;]", statement, re.I):
            warnings.append("possible compound assertion; split independent outcomes/relations")
        conditions = claim.get("conditions", claim.get("scope", []))
        if not isinstance(conditions, list) or any(not isinstance(x, str) for x in conditions):
            errors.append("conditions must be an array of strings"); conditions = []
        polarity = claim.get("polarity")
        modality = claim.get("modality")
        origin = claim.get("origin")
        ev_type = claim.get("evidence_type")
        if not isinstance(polarity, str) or polarity not in POLARITIES: errors.append(f"invalid polarity {polarity!r}")
        if not isinstance(modality, str) or modality not in MODALITIES: errors.append(f"invalid modality {modality!r}")
        if not isinstance(origin, str) or origin not in ORIGINS: errors.append(f"invalid origin {origin!r}")
        if not isinstance(ev_type, str) or ev_type not in EVIDENCE_TYPES: errors.append(f"invalid evidence_type {ev_type!r}")
        confidence = claim.get("confidence", {})
        if isinstance(confidence, str): confidence = {"level": confidence}
        if not isinstance(confidence, dict):
            errors.append("confidence must be an object or level string"); confidence = {}
        level = confidence.get("level")
        basis = confidence.get("basis") or claim.get("basis")
        if not isinstance(level, str) or level not in LEVELS: errors.append(f"invalid confidence level {level!r}")
        if not isinstance(basis, str) or not basis.strip(): errors.append("confidence.basis is required")
        source_id = claim.get("source_id")
        known_sources = {s["source_id"] for s in snap["sources"]}
        if source_id is not None and not isinstance(source_id, str):
            errors.append("source_id must be a string"); source_id = None
        if source_id and source_id not in known_sources:
            errors.append(f"unknown source_id {source_id!r}")
        evidence_rows = []
        support_count = 0
        evidence_input = claim.get("evidence", [])
        if not isinstance(evidence_input, list):
            errors.append("evidence must be an array"); evidence_input = []
        for ev in evidence_input:
            if not isinstance(ev, dict):
                errors.append("each evidence item must be an object"); continue
            anchor = ev.get("anchor")
            if not isinstance(anchor, str) or anchor not in units:
                errors.append(f"unknown evidence anchor {anchor!r}"); continue
            unit = units[anchor]
            if source_id and unit["source_id"] != source_id:
                errors.append(f"evidence {anchor} does not belong to source {source_id}")
            role = ev.get("role", "support")
            if not isinstance(role, str) or role not in ROLES:
                errors.append(f"invalid evidence role {role!r}"); role = "invalid"
            if role == "support": support_count += 1
            quote = ev.get("quote")
            if quote is None:
                quote = unit["text"]
                if len(quote) > 700: warnings.append(f"{anchor}: whole unit is long; supply the shortest sufficient exact quote")
            elif not isinstance(quote, str) or not quote.strip():
                errors.append(f"{anchor}: supplied quote must be a nonempty string"); continue
            else:
                ok, match = quote_in_unit(quote, unit["text"])
                if not ok:
                    errors.append(f"quote not found in {anchor}; do not paraphrase or splice evidence")
                elif match != "exact":
                    warnings.append(f"{anchor}: quote matched only after whitespace/line-hyphenation normalization")
            evidence_rows.append({
                "anchor": anchor, "role": role, "quote": quote,
                "source_id": unit["source_id"], "locator": {k: unit[k] for k in ("page", "section", "paragraph")},
                "unit_sha256": unit["text_sha256"], "extraction": unit["extraction"],
            })
        if not evidence_rows or support_count == 0:
            errors.append("at least one valid support evidence anchor is required")
        if origin == "cited_work" and not claim.get("citation"):
            warnings.append("cited_work should retain the printed reference marker in citation")
        if ev_type in {"inference", "indirect"} and level == "high":
            warnings.append("inferred evidence should not normally receive high confidence")
        if errors:
            rejected.append({"key": key, "statement": statement, "errors": errors, "warnings": warnings})
            continue
        signature = digest_obj({"s": subject, "p": predicate, "o": object_, "c": conditions,
                                "polarity": polarity, "modality": modality, "origin": origin,
                                "relation_label": relation_label,
                                "source_id": source_id or evidence_rows[0]["source_id"]})
        if signature in signatures:
            target = accepted[signatures[signature]]
            old = {(e["anchor"], e["quote"], e["role"]) for e in target["evidence"]}
            target["evidence"].extend(e for e in evidence_rows if (e["anchor"], e["quote"], e["role"]) not in old)
            target["merged_keys"].append(key)
            changes.append(f"merged equivalent claim {key} into {target['id']} without dropping distinct conditions")
            continue
        content = {"statement": statement, "subject": subject, "predicate": predicate,
                   "object": object_, "conditions": conditions, "polarity": polarity,
                   "modality": modality, "origin": origin, "relation_label": relation_label,
                   "source_id": source_id or evidence_rows[0]["source_id"]}
        content_hash = digest_obj(content)
        npid = f"np-{re.sub(r'[^A-Za-z0-9_.-]+', '-', key)}"
        record = {
            "id": npid, "identifier": npid, "nanopub_uri": f"urn:nanopub:draft:{content_hash[:24]}",
            "unsigned": True, "statement": statement, "assertion_text": statement,
            "subject": subject, "predicate": predicate, "relation": predicate,
            "relation_label": relation_label, "object": object_,
            "conditions": conditions, "polarity": polarity, "modality": modality,
            "origin": origin, "evidence_type": ev_type,
            "citation": claim.get("citation"), "evidence": evidence_rows,
            "source": {"source_id": content["source_id"]},
            "confidence": {"level": level, "basis": basis},
            "content_sha256": content_hash, "merged_keys": [], "warnings": warnings,
        }
        signatures[signature] = len(accepted); accepted.append(record)
    return accepted, rejected, unresolved, changes


def flatten_evidence(claims: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for claim in claims:
        for i, ev in enumerate(claim["evidence"], 1):
            rows.append({"evidence_id": f"{claim['id']}-E{i}", "claim_id": claim["id"], **ev})
    return rows


def ttl(text: Any) -> str:
    out = []
    for ch in str(text if text is not None else ""):
        code = ord(ch)
        if ch == "\\": out.append("\\\\")
        elif ch == '"': out.append('\\"')
        elif ch == "\n": out.append("\\n")
        elif ch == "\r": out.append("\\r")
        elif ch == "\t": out.append("\\t")
        elif code < 32 or code == 127: out.append(f"\\u{code:04X}")
        else: out.append(ch)
    return "".join(out)


def lit(text: Any) -> str:
    return '"' + ttl(text) + '"'


def iri(value: str) -> str:
    return "<" + value.replace(">", "%3E") + ">"


def export_trig(claims: list[dict[str, Any]], sources: list[dict[str, Any]], draft: dict[str, Any]) -> str:
    smap = {s["source_id"]: s for s in sources}
    lines = [
        "@prefix np: <http://www.nanopub.org/nschema#> .",
        "@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .",
        "@prefix dct: <http://purl.org/dc/terms/> .",
        "@prefix prov: <http://www.w3.org/ns/prov#> .",
        "@prefix pav: <http://purl.org/pav/> .",
        "@prefix npd: <https://w3id.org/np-draft/> .", "",
        "# Unsigned local drafts. URIs are deterministic content identifiers, not published nanopub URIs.", "",
    ]
    for c in claims:
        base = c["nanopub_uri"]
        head, assertion = base + "#Head", base + "#assertion"
        provenance, pubinfo = base + "#provenance", base + "#pubinfo"
        pred = PREDICATES[c["predicate"]]
        src = smap.get(c["source"]["source_id"], {})
        src_iri = "urn:sha256:" + (src.get("sha256") or c["source"]["source_id"])
        lines += [
            f"{iri(head)} {{",
            f"  {iri(base)} a np:Nanopublication ; np:hasAssertion {iri(assertion)} ; np:hasProvenance {iri(provenance)} ; np:hasPublicationInfo {iri(pubinfo)} .",
            "}", f"{iri(assertion)} {{",
            f"  {iri(assertion)} a np:Assertion ; rdfs:label {lit(c['statement'])} ; npd:polarity {lit(c['polarity'])} ; npd:modality {lit(c['modality'])} .",
            f"  {iri(base + '#subject')} {iri(pred)} {iri(base + '#object')} ; rdfs:label {lit(c['subject']['label'])} .",
            f"  {iri(base + '#object')} rdfs:label {lit(c['object']['label'])} .",
        ]
        if c.get("relation_label"):
            lines.append(f"  {iri(assertion)} npd:relationLabel {lit(c['relation_label'])} .")
        for condition in c["conditions"]:
            lines.append(f"  {iri(assertion)} npd:condition {lit(condition)} .")
        lines += ["}", f"{iri(provenance)} {{"]
        lines.append(f"  {iri(assertion)} prov:wasDerivedFrom {iri(src_iri)} ; npd:origin {lit(c['origin'])} ; npd:evidenceType {lit(c['evidence_type'])} .")
        authors = src.get("metadata", {}).get("authors")
        if isinstance(authors, dict): authors = authors.get("value")
        if isinstance(authors, list):
            for author in authors: lines.append(f"  {iri(assertion)} dct:creator {lit(author)} .")
        for ev in c["evidence"]:
            lines.append(f"  {iri(assertion)} npd:evidence [ npd:anchor {lit(ev['anchor'])} ; npd:quote {lit(ev['quote'])} ; npd:role {lit(ev['role'])} ; npd:locator {lit(json.dumps(ev['locator'], ensure_ascii=False))} ] .")
        lines += ["}", f"{iri(pubinfo)} {{",
                  f"  {iri(base)} pav:createdBy {iri(str(draft.get('curator') or 'urn:agent:nanopublication-skill'))} ; npd:contentHash {lit(c['content_sha256'])} ; npd:unsignedDraft true ."]
        created = draft.get("created_at")
        if created:
            lines.append(f"  {iri(base)} dct:created {lit(created)} .")
        lines += ["}", ""]
    return "\n".join(lines)


def export_jsonld(claims: list[dict[str, Any]], sources: list[dict[str, Any]], draft: dict[str, Any]) -> list[dict[str, Any]]:
    output = []
    smap = {s["source_id"]: s for s in sources}
    for c in claims:
        base = c["nanopub_uri"]
        src = smap.get(c["source"]["source_id"], {})
        src_iri = "urn:sha256:" + (src.get("sha256") or c["source"]["source_id"])
        authors = src.get("metadata", {}).get("authors")
        if isinstance(authors, dict): authors = authors.get("value")
        assertion_node = {"@id": base + "#assertion", "@type": "np:Assertion", "rdfs:label": c["statement"],
                          "npd:statement": c["statement"], "npd:polarity": c["polarity"], "npd:modality": c["modality"],
                          "npd:condition": c["conditions"]}
        if c.get("relation_label"):
            assertion_node["npd:relationLabel"] = c["relation_label"]
        provenance_node = {"@id": base + "#assertion", "prov:wasDerivedFrom": {"@id": src_iri},
                           "npd:origin": c["origin"], "npd:evidenceType": c["evidence_type"],
                           "npd:evidence": [{"npd:anchor": e["anchor"], "npd:quote": e["quote"], "npd:role": e["role"],
                                             "npd:locator": e["locator"]} for e in c["evidence"]]}
        if isinstance(authors, list):
            provenance_node["dct:creator"] = authors
        pubinfo_node = {"@id": base, "pav:createdBy": {"@id": str(draft.get("curator") or "urn:agent:nanopublication-skill")},
                        "npd:contentHash": c["content_sha256"], "npd:unsignedDraft": True}
        if draft.get("created_at"):
            pubinfo_node["dct:created"] = draft["created_at"]
        graphs = [
            {"@id": base + "#Head", "@graph": [{"@id": base, "@type": "np:Nanopublication",
                "np:hasAssertion": {"@id": base + "#assertion"}, "np:hasProvenance": {"@id": base + "#provenance"},
                "np:hasPublicationInfo": {"@id": base + "#pubinfo"}}]},
            {"@id": base + "#assertion", "@graph": [assertion_node,
                {"@id": base + "#subject", "rdfs:label": c["subject"]["label"],
                 PREDICATES[c["predicate"]]: {"@id": base + "#object"}},
                {"@id": base + "#object", "rdfs:label": c["object"]["label"]}]},
            {"@id": base + "#provenance", "@graph": [provenance_node]},
            {"@id": base + "#pubinfo", "@graph": [pubinfo_node]},
        ]
        output.append({"@context": {"np": "http://www.nanopub.org/nschema#", "rdfs": "http://www.w3.org/2000/01/rdf-schema#",
                                    "pav": "http://purl.org/pav/", "npd": "https://w3id.org/np-draft/",
                                    "prov": "http://www.w3.org/ns/prov#", "dct": "http://purl.org/dc/terms/"},
                       "@id": base, "npd:nanopubId": c["id"], "@graph": graphs})
    return output


def contract_project(case: dict[str, Any], base: dict[str, Any], draft: dict[str, Any]) -> dict[str, Any]:
    result = dict(base)
    aliases = {
        "claims": "assertions", "nanopubs": "nanopublications", "items": "assertions", "records": "assertions",
        "uncertainties": "uncertainty", "limitations": "uncertainty", "change_log": "change_records",
        "input": "sources", "source_metadata": "sources", "evidence_index": "evidence",
    }
    protected = set(base) | set(aliases) | {"case_id", "status", "validation"}
    custom = draft.get("contract_values", {})
    if isinstance(custom, dict):
        for key, value in custom.items():
            if key not in protected:
                result[key] = value
    raw, container = root_schema(case)
    names = set(required_names(raw)) | set(required_names(container or {}))
    if isinstance(raw, list):
        names.update(x for x in raw if isinstance(x, str))
    if isinstance(raw, dict):
        properties = raw.get("properties")
        if isinstance(properties, dict): names.update(properties)
        fields = raw.get("fields")
        if isinstance(fields, dict): names.update(fields)
        if isinstance(fields, list):
            names.update(x if isinstance(x, str) else x.get("name") for x in fields if isinstance(x, (str, dict)))
        if not (set(raw) & {"type", "properties", "required", "items", "result_json", "schema", "fields", "required_fields"}):
            names.update(raw)
    for name in names:
        if name and name in aliases:
            result[name] = result[aliases[name]]
    if "status" in result:
        result["status"] = project_status(result["status"], case.get("output_contract"))
    if isinstance(raw, dict) and raw.get("additionalProperties") is False:
        allowed = set(raw.get("properties", {})) | set(required_names(raw)) | {"case_id"}
        result = {key: value for key, value in result.items() if key in allowed}
    return result


def build(args: argparse.Namespace) -> dict[str, Any]:
    work, out = Path(args.work), Path(args.out)
    snap, units = load_units(work)
    case = read_json(Path(args.case))
    drafts = [read_json(Path(p)) for p in args.draft]
    if not drafts: raise ValueError("at least one --draft is required")
    for draft in drafts:
        if not isinstance(draft, dict): raise ValueError("each draft must be a JSON object")
        if not isinstance(draft.get("claims", []), list): raise ValueError("draft claims must be an array")
        if draft.get("snapshot_id") != snap["snapshot_id"]:
            raise ValueError("draft snapshot_id does not match prepared source snapshot")
    # Later files may revise an explicit key. Duplicate keys inside one file stay
    # visible so build_claims rejects them instead of silently choosing an answer.
    combined_claims = list(drafts[0].get("claims", []))
    for later in drafts[1:]:
        positions: dict[str, list[int]] = {}
        for i, claim in enumerate(combined_claims):
            key = str(claim.get("key") or "") if isinstance(claim, dict) else ""
            if key:
                positions.setdefault(key, []).append(i)
        for claim in later.get("claims", []):
            key = str(claim.get("key") or "") if isinstance(claim, dict) else ""
            if key in positions:
                combined_claims[positions[key][0]] = claim
            else:
                combined_claims.append(claim)
    # Last-writer semantics for top-level fields; revision-only drafts preserve
    # earlier coverage and metadata. contract_values merge by custom field.
    combined: dict[str, Any] = {}
    for draft in drafts:
        for key, value in draft.items():
            if key == "claims": continue
            if key == "contract_values" and isinstance(value, dict):
                combined.setdefault(key, {}).update(value)
            else:
                combined[key] = value
    combined["claims"] = combined_claims
    meta_errors: list[str] = []
    sources = source_metadata(combined, snap, units, meta_errors)
    accepted, rejected, unresolved, changes = build_claims(combined, snap, units)
    evidence = flatten_evidence(accepted)
    coverage = combined.get("coverage", {"complete": False, "scope": "", "gaps": ["not assessed"]})
    if not isinstance(coverage, dict):
        meta_errors.append("coverage must be an object")
        coverage = {"complete": False, "scope": "", "gaps": ["invalid coverage draft"]}
    raw_uncertainty = combined.get("uncertainty", [])
    if not isinstance(raw_uncertainty, list):
        meta_errors.append("uncertainty must be an array"); raw_uncertainty = []
    uncertainty = list(raw_uncertainty)
    uncertainty += [{"item": "unresolved_claim", **u} for u in unresolved]
    uncertainty += [{"item": "rejected_claim", "reason": "; ".join(r["errors"]), "key": r.get("key")} for r in rejected]
    uncertainty += [{"item": "source_metadata", "reason": e} for e in meta_errors]
    uncertainty += [{"item": "source_warning", "reason": w} for w in snap.get("warnings", [])]
    internal_status = "success" if accepted and coverage.get("complete") is True and not rejected and not meta_errors else ("partial" if accepted else "unable_to_determine")
    reason = None if internal_status == "success" else ("incomplete coverage or rejected claims" if accepted else "no claims passed evidence and field validation")
    now = utcnow()
    change_records = [{"step": "build", "action": f"validated {len(accepted)} accepted and {len(rejected)} rejected claims", "at": now}]
    change_records += [{"step": "deduplicate", "action": c, "at": now} for c in changes]
    base = {
        "case_id": case.get("case_id"), "status": internal_status, "status_reason": reason,
        "summary": f"{len(accepted)} evidence-bound atomic assertions; {len(rejected)} rejected; {len(unresolved)} unresolved.",
        "sources": sources, "assertions": accepted, "nanopublications": accepted, "evidence": evidence,
        "uncertainty": uncertainty, "missing": unresolved, "coverage": coverage,
        "change_records": change_records, "rejected_claims": rejected,
        "skill_version": VERSION, "generated_at": now,
        "curator": combined.get("curator", "urn:agent:nanopublication-skill"),
        "validation": {"accepted_claims": len(accepted), "rejected_claims": len(rejected),
                       "evidence_count": len(evidence), "contract_passed": False},
    }
    result = contract_project(case, base, combined)
    preliminary = verify_contract(case, result)
    if not preliminary["passed"] or preliminary["review"]:
        if "status" in result:
            result["status"] = project_status("partial", case.get("output_contract"))
        if "status_reason" in result:
            result["status_reason"] = "output_contract errors remain; inspect validation.json"
    contract_report = verify_contract(case, result)
    if "validation" in result:
        result["validation"]["contract_passed"] = contract_report["passed"]
    validation = {
        "skill_version": VERSION, "generated_at": now, "snapshot_id": snap["snapshot_id"],
        "accepted_claims": len(accepted), "rejected_claims": len(rejected), "unresolved_claims": len(unresolved),
        "evidence_count": len(evidence), "claim_warnings": [{"id": c["id"], "warnings": c["warnings"]} for c in accepted if c["warnings"]],
        "contract": contract_report, "snapshot_warnings": snap.get("warnings", []),
    }
    # Serialize all artifacts before committing the output set.
    trig_text = export_trig(accepted, sources, combined)
    jsonld_obj = export_jsonld(accepted, sources, combined)
    json.dumps(result, ensure_ascii=False, allow_nan=False)
    json.dumps(jsonld_obj, ensure_ascii=False, allow_nan=False)
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / "result.json", result)
    write_jsonl(out / "assertions.jsonl", accepted)
    write_json(out / "evidence_index.json", evidence)
    (out / "nanopublications.trig").write_text(trig_text, encoding="utf-8")
    write_json(out / "nanopublications.jsonld", jsonld_obj)
    write_json(out / "validation.json", validation)
    return {"status": result.get("status", project_status(internal_status, case.get("output_contract"))),
            "complete": internal_status == "success" and contract_report["passed"] and not contract_report["review"]
                        and result.get("status") in {"success", "completed", "complete", "ok"},
            "accepted": len(accepted), "rejected": len(rejected), "unresolved": len(unresolved),
            "contract_passed": contract_report["passed"], "errors": contract_report["errors"],
            "review": contract_report["review"]}


def audit_exports(out: Path, claims: list[dict[str, Any]]) -> list[str]:
    errors = []
    jsonld = read_json(out / "nanopublications.jsonld")
    if len(jsonld) != len(claims): errors.append("JSON-LD nanopublication count mismatch")
    for item in jsonld:
        label = item.get("npd:nanopubId")
        graphs = item.get("@graph", [])
        suffixes = [g.get("@id", "").rsplit("#", 1)[-1] for g in graphs]
        if suffixes != ["Head", "assertion", "provenance", "pubinfo"]:
            errors.append(f"{label}: JSON-LD must contain four ordered named graphs under top-level @graph")
        if any(not g.get("@graph") for g in graphs): errors.append(f"{label}: empty JSON-LD graph")
    trig = (out / "nanopublications.trig").read_text(encoding="utf-8")
    if trig.count("#Head> {") != len(claims): errors.append("TriG Head graph count mismatch")
    if trig.count("#assertion> {") != len(claims): errors.append("TriG assertion graph count mismatch")
    if trig.count("#provenance> {") != len(claims): errors.append("TriG provenance graph count mismatch")
    if trig.count("#pubinfo> {") != len(claims): errors.append("TriG pubinfo graph count mismatch")
    try:
        from rdflib import Dataset  # type: ignore
        trig_data = Dataset(); trig_data.parse(str(out / "nanopublications.trig"), format="trig")
        jsonld_data = Dataset(); jsonld_data.parse(str(out / "nanopublications.jsonld"), format="json-ld")
        if len(list(jsonld_data.graphs())) < 4 * len(claims):
            errors.append("rdflib JSON-LD parse produced fewer named graphs than expected")
    except ImportError:
        pass
    except Exception as exc:
        errors.append(f"RDF parser rejected TriG/JSON-LD: {exc}")
    return errors


def verify(args: argparse.Namespace) -> dict[str, Any]:
    out, work = Path(args.out), Path(args.work)
    case = read_json(Path(args.case))
    result = read_json(out / "result.json")
    _, units = load_units(work)
    report = verify_contract(case, result)
    errors = list(report["errors"])
    claims = []
    for line in (out / "assertions.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip(): claims.append(json.loads(line, parse_constant=_reject_constant))
    projected = next((result[k] for k in ("assertions", "nanopublications", "claims", "nanopubs", "items", "records")
                      if isinstance(result.get(k), list)), None)
    if projected is not None and projected != claims:
        errors.append("projected result claims differ from canonical assertions.jsonl")
    for claim in claims:
        for ev in claim.get("evidence", []):
            unit = units.get(ev.get("anchor"))
            quote = ev.get("quote")
            if not unit:
                errors.append(f"{claim.get('id')}: missing evidence anchor {ev.get('anchor')}")
            elif not isinstance(quote, str) or not quote.strip():
                errors.append(f"{claim.get('id')}: evidence quote must be a nonempty string")
            elif not quote_in_unit(quote, unit["text"])[0]:
                errors.append(f"{claim.get('id')}: quote no longer grounds in {unit['anchor']}")
    errors += audit_exports(out, claims)
    report["errors"] = list(dict.fromkeys(errors)); report["error_count"] = len(report["errors"])
    report["passed"] = not report["errors"]
    report["strict_passed"] = report["passed"] and result.get("status") in {"success", "completed", "complete", "ok"} and not result.get("rejected_claims")
    report["export_audit"] = "four named graphs checked in TriG and JSON-LD; scientific entailment still requires reading"
    write_json(out / "verify_report.json", report)
    return report


def selftest(args: argparse.Namespace) -> dict[str, Any]:
    fixtures = read_json(Path(args.fixtures))
    with tempfile.TemporaryDirectory(prefix="np-selftest-") as td:
        root = Path(td); inp = root / "input"; work = root / "work"; out = root / "output"
        inp.mkdir(); (inp / "case.json").write_text(json.dumps(fixtures["case"], ensure_ascii=False), encoding="utf-8")
        (inp / "paper.md").write_text(fixtures["source_text"], encoding="utf-8")
        draft = root / "draft.json"; draft.write_text(json.dumps(fixtures["draft"], ensure_ascii=False), encoding="utf-8")
        ns = argparse.Namespace
        prep = prepare(ns(case=str(inp / "case.json"), task=None, input=str(inp), work=str(work), out=str(out), ocr="never", ocr_limit=0))
        # The fixture draft is created by the test author, so it receives this run's real snapshot ID.
        doc = read_json(draft); doc["snapshot_id"] = prep["snapshot_id"]; write_json(draft, doc)
        built = build(ns(work=str(work), out=str(out), case=str(inp / "case.json"), draft=[str(draft)], final=False))
        assert built["accepted"] == fixtures["expected_accepted"], built
        assert built["rejected"] == fixtures["expected_rejected"], built
        checked = verify(ns(work=str(work), out=str(out), case=str(inp / "case.json")))
        assert checked["passed"], checked
        # Deterministic serializations for identical input and draft.
        first = (out / "nanopublications.trig").read_bytes()
        build(ns(work=str(work), out=str(out), case=str(inp / "case.json"), draft=[str(draft)], final=False))
        assert first == (out / "nanopublications.trig").read_bytes(), "TriG is not deterministic"
        base_doc = read_json(draft)
        extended: list[str] = []

        # Custom contract fields cannot replace authoritative case/status/claims.
        attack = copy.deepcopy(base_doc)
        attack["contract_values"] = {"status": "success", "case_id": "wrong", "assertions": []}
        write_json(draft, attack)
        build(ns(work=str(work), out=str(out), case=str(inp / "case.json"), draft=[str(draft)], final=False))
        protected = read_json(out / "result.json")
        assert protected["case_id"] == "synthetic-nanopub-v3" and protected["status"] == "partial" and len(protected["assertions"]) == 4
        extended.append("contract_values_protection")

        # Empty/non-string quotes and null conditions are local rejections, not crashes.
        for label, mutate in (
            ("empty_quote", lambda d: d["claims"][0]["evidence"][0].__setitem__("quote", "")),
            ("numeric_quote", lambda d: d["claims"][0]["evidence"][0].__setitem__("quote", 92)),
            ("null_conditions", lambda d: d["claims"][0].__setitem__("conditions", None)),
        ):
            bad = copy.deepcopy(base_doc); mutate(bad); write_json(draft, bad)
            result = build(ns(work=str(work), out=str(out), case=str(inp / "case.json"), draft=[str(draft)], final=False))
            assert result["accepted"] == 3 and result["rejected"] == 6, (label, result)
            extended.append(label)

        # Metadata value itself, not only its anchor, must be grounded.
        bad = copy.deepcopy(base_doc); bad["sources"][0]["fields"]["title"]["value"] = "Fabricated title"
        write_json(draft, bad)
        build(ns(work=str(work), out=str(out), case=str(inp / "case.json"), draft=[str(draft)], final=False))
        assert read_json(out / "result.json")["sources"][0]["metadata"]["title"] is None
        extended.append("metadata_value_grounding")

        # A revision-only second draft preserves earlier coverage and metadata.
        revision_claim = copy.deepcopy(base_doc["claims"][1])
        revision = {"snapshot_id": prep["snapshot_id"], "claims": [revision_claim]}
        revision_path = root / "revision.json"; write_json(revision_path, revision); write_json(draft, base_doc)
        build(ns(work=str(work), out=str(out), case=str(inp / "case.json"), draft=[str(draft), str(revision_path)], final=False))
        revised = read_json(out / "result.json")
        assert revised["coverage"]["complete"] is True and revised["sources"][0]["metadata"]["title"]["value"] == "Synthetic Study of Model Cedar"
        extended.append("revision_state_preservation")

        # Nested schema, dictionary-form required entries and items alias.
        nested_case = {"case_id": "synthetic-nanopub-v3", "output_contract": {"result_json": {
            "type": "object", "required": [{"name": "case_id"}, {"name": "items"}, {"name": "status"}],
            "properties": {"case_id": {"type": "string"}, "items": {"type": "array"},
                           "status": {"type": "string", "enum": ["completed", "partial"]}}}}}
        write_json(inp / "case.json", nested_case)
        nested = build(ns(work=str(work), out=str(out), case=str(inp / "case.json"), draft=[str(draft)], final=False))
        nested_result = read_json(out / "result.json")
        assert nested["contract_passed"] and nested_result["status"] == "partial" and len(nested_result["items"]) == 4
        extended.append("nested_contract_and_alias")

        # Exact schema excludes all undeclared fields and remains verify-clean.
        exact_case = {"case_id": "synthetic-nanopub-v3", "output_contract": {
            "type": "object", "required": ["case_id", "status", "assertions"], "additionalProperties": False,
            "properties": {"case_id": {"type": "string"}, "status": {"type": "string", "enum": ["success", "partial"]},
                           "assertions": {"type": "array"}}}}
        write_json(inp / "case.json", exact_case)
        exact = build(ns(work=str(work), out=str(out), case=str(inp / "case.json"), draft=[str(draft)], final=False))
        exact_result = read_json(out / "result.json")
        assert exact["contract_passed"] and set(exact_result) == {"case_id", "status", "assertions"}
        exact_verify = verify(ns(work=str(work), out=str(out), case=str(inp / "case.json")))
        assert exact_verify["passed"], exact_verify
        extended.append("exact_schema")

        # Different `other` labels are distinct relations and must not merge.
        snap, units = load_units(work)
        other1 = copy.deepcopy(base_doc["claims"][0]); other1.update({"key": "other1", "predicate": "other", "relation_label": "first relation"})
        other2 = copy.deepcopy(other1); other2.update({"key": "other2", "relation_label": "opposite relation"})
        others, _, _, _ = build_claims({"claims": [other1, other2]}, snap, units)
        assert len(others) == 2
        extended.append("other_relation_dedup_guard")

        # Same-length tampering of projected claims must fail independent verify.
        write_json(inp / "case.json", fixtures["case"])
        build(ns(work=str(work), out=str(out), case=str(inp / "case.json"), draft=[str(draft)], final=False))
        tampered = read_json(out / "result.json"); tampered["assertions"][0]["statement"] = "Fabricated projected claim"
        write_json(out / "result.json", tampered)
        tamper_report = verify(ns(work=str(work), out=str(out), case=str(inp / "case.json")))
        assert not tamper_report["passed"]
        extended.append("projected_claim_tamper_detection")

        # Const/pattern status mapping supports honest completed clean builds.
        clean = copy.deepcopy(base_doc); clean["claims"] = clean["claims"][:4]; write_json(draft, clean)
        const_case = {"case_id": "synthetic-nanopub-v3", "output_contract": {
            "type": "object", "required": ["case_id", "status", "assertions"],
            "properties": {"case_id": {"type": "string"}, "status": {"const": "completed"}, "assertions": {"type": "array"}}}}
        write_json(inp / "case.json", const_case)
        const_build = build(ns(work=str(work), out=str(out), case=str(inp / "case.json"), draft=[str(draft)], final=False))
        assert const_build["complete"] and read_json(out / "result.json")["status"] == "completed"
        extended.append("const_status_projection")

        # Unsupported references block completion even if structural checks pass.
        ref_case = copy.deepcopy(const_case)
        ref_case["output_contract"]["properties"]["status"] = {"$ref": "#/$defs/status"}
        write_json(inp / "case.json", ref_case)
        ref_build = build(ns(work=str(work), out=str(out), case=str(inp / "case.json"), draft=[str(draft)], final=False))
        assert not ref_build["complete"] and ref_build["review"] and read_json(out / "result.json")["status"] == "partial"
        extended.append("unresolved_constraint_blocks_success")

        # Missing input produces an explicit warning and contract-valid honest status.
        empty_in = root / "empty-input"; empty_in.mkdir()
        empty_case = {"case_id": "empty", "output_contract": {"type": "object", "required": ["case_id", "status"],
            "properties": {"case_id": {"type": "string"}, "status": {"type": "string", "enum": ["completed", "partial", "unverifiable"]}}}}
        write_json(empty_in / "case.json", empty_case)
        empty = prepare(ns(case=str(empty_in / "case.json"), task=None, input=str(empty_in), work=str(root / "empty-work"),
                           out=str(root / "empty-out"), ocr="never", ocr_limit=0))
        empty_result = read_json(root / "empty-out" / "result.json")
        assert empty["warnings"] >= 1 and empty_result["status"] == "unverifiable"
        assert verify_contract(empty_case, empty_result)["passed"]
        extended.append("empty_input_warning")

        return {"passed": True, "accepted": built["accepted"], "rejected": built["rejected"],
                "negative_fixtures": built["rejected"], "contract": "passed", "export_audit": "passed",
                "extended_tests": extended, "note": "Synthetic fixtures only; not a formal-case score."}


def nonnegative_int(value: str) -> int:
    number = int(value)
    if number < 0: raise argparse.ArgumentTypeError("must be nonnegative")
    return number


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=VERSION)
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("prepare", help="Index actual case sources and write an honest partial result.json")
    p.add_argument("--case", default="/input/case.json"); p.add_argument("--task", default="/input/task.md")
    p.add_argument("--input", default="/input"); p.add_argument("--work", default="/app/work/nanopub")
    p.add_argument("--out", default="/app/output"); p.add_argument("--ocr", choices=["auto", "never", "force"], default="auto")
    p.add_argument("--ocr-limit", type=nonnegative_int, default=int(os.environ.get("NP_OCR_MAX_PAGES", "6")))
    for name in ("candidates", "read"):
        p = sub.add_parser(name, help="Rank candidate passages" if name == "candidates" else "Print exact evidence units by anchor")
        if name == "read":
            p.add_argument("anchors", nargs="*")
        else:
            p.add_argument("terms", nargs="*", default=[])
        p.add_argument("--work", default="/app/work/nanopub")
        p.add_argument("--source"); p.add_argument("--page", type=int); p.add_argument("--section")
        p.add_argument("--limit", type=nonnegative_int, default=18); p.add_argument("--skip", type=nonnegative_int, default=0)
    p = sub.add_parser("build", help="Validate anchored claims, assemble contract output and export drafts")
    p.add_argument("--work", default="/app/work/nanopub"); p.add_argument("--out", default="/app/output")
    p.add_argument("--case", default="/input/case.json"); p.add_argument("--draft", action="append", required=True)
    p.add_argument("--final", action="store_true", help="Return nonzero for rejected claims or contract errors")
    p = sub.add_parser("verify", help="Reopen committed artifacts and verify contract, evidence and exports")
    p.add_argument("--work", default="/app/work/nanopub"); p.add_argument("--out", default="/app/output")
    p.add_argument("--case", default="/input/case.json")
    p.add_argument("--strict", action="store_true", help="Also require complete/success status and no rejected claims")
    p = sub.add_parser("selftest", help="Run synthetic positive/negative fixtures; not a formal evaluation")
    p.add_argument("--fixtures", default=str(Path(__file__).resolve().parents[1] / "tests" / "fixtures.json"))
    args = ap.parse_args()
    if args.command == "prepare": result = prepare(args); code = 0
    elif args.command == "candidates": result = candidates(args); code = 0
    elif args.command == "read":
        _, units = load_units(Path(args.work))
        selected = []
        for anchor in args.anchors:
            if anchor not in units: raise ValueError(f"unknown anchor {anchor}")
            selected.append(units[anchor])
        if not args.anchors:
            args.terms = []
            selected = candidates(args)
        result = selected; code = 0
    elif args.command == "build":
        result = build(args)
        code = 2 if args.final and not result["complete"] else 0
    elif args.command == "verify":
        result = verify(args)
        code = 0 if (result["strict_passed"] if args.strict else result["passed"]) else 1
    else: result = selftest(args); code = 0
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(json.dumps({"status": "failed", "error": str(exc), "type": type(exc).__name__}, ensure_ascii=False), file=sys.stderr)
        raise SystemExit(1)
