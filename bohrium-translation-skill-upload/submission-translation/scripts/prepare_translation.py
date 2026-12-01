#!/usr/bin/env python3
"""Prepare source-grounded translation units from real input files.

Stdlib-only except PDF/DOCX extraction helpers already present in the runtime.
The script never translates text and never discards unreadable pages silently.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import unicodedata
import zipfile
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET

SOURCE_EXTS = {".pdf", ".md", ".markdown", ".txt", ".tex", ".json", ".xml", ".html", ".htm", ".docx"}
SKIP_NAMES = {"case.json", "task.md"}


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFC", text).replace("\r\n", "\n").replace("\r", "\n")
    text = "\n".join(line.rstrip() for line in text.split("\n"))
    return text.strip()


def read_text(path: Path) -> str:
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            pass
    raise ValueError(f"cannot decode {path} as UTF-8/GB18030; inspect encoding explicitly")


def case_paths(case: object, input_dir: Path) -> list[Path]:
    found: list[Path] = []

    def walk(value: object) -> None:
        if isinstance(value, dict):
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)
        elif isinstance(value, str) and len(value) < 4096:
            candidate = Path(value)
            for path in (candidate, input_dir / candidate):
                try:
                    if path.is_file() and path.name not in SKIP_NAMES and path.suffix.lower() in SOURCE_EXTS:
                        found.append(path.resolve())
                        break
                except OSError:
                    pass

    walk(case)
    return list(dict.fromkeys(found))


def discover_inputs(input_dir: Path) -> tuple[list[Path], dict, list[str]]:
    warnings: list[str] = []
    case_path = input_dir / "case.json"
    case: dict = {}
    if case_path.exists():
        try:
            case = json.loads(case_path.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"case.json parse failed: {exc}")
    paths = case_paths(case, input_dir) if case else []
    if not paths:
        paths = sorted(
            (p.resolve() for p in input_dir.rglob("*") if p.is_file()
             and p.name not in SKIP_NAMES and p.suffix.lower() in SOURCE_EXTS),
            key=lambda p: str(p),
        )
    if not paths:
        warnings.append("no readable source files discovered")
    return paths, case, warnings


def pdf_page_texts(path: Path, warnings: list[str]) -> list[tuple[int, str]]:
    pages = 0
    info = subprocess.run(["pdfinfo", str(path)], capture_output=True, text=True)
    if info.returncode == 0:
        match = re.search(r"^Pages:\s+(\d+)", info.stdout, re.M)
        if match:
            pages = int(match.group(1))
    if pages:
        result = []
        for page in range(1, pages + 1):
            proc = subprocess.run(
                ["pdftotext", "-f", str(page), "-l", str(page), "-enc", "UTF-8", str(path), "-"],
                capture_output=True, text=True,
            )
            text = normalize_text(proc.stdout) if proc.returncode == 0 else ""
            if proc.returncode != 0:
                warnings.append(f"{path.name} page {page}: pdftotext failed: {proc.stderr.strip()[:160]}")
            if not text:
                warnings.append(f"{path.name} page {page}: no usable text layer; OCR/render review required")
            result.append((page, text))
        return result
    proc = subprocess.run(["pdftotext", "-enc", "UTF-8", str(path), "-"], capture_output=True, text=True)
    if proc.returncode != 0:
        warnings.append(f"{path.name}: PDF extraction failed: {proc.stderr.strip()[:160]}")
        return []
    texts = [normalize_text(x) for x in proc.stdout.split("\f")]
    if not any(texts):
        warnings.append(f"{path.name}: no usable text layer; OCR/render review required")
    return [(i + 1, text) for i, text in enumerate(texts) if text]


def docx_paragraphs(path: Path) -> list[str]:
    with zipfile.ZipFile(path) as archive:
        root = ET.fromstring(archive.read("word/document.xml"))
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    paragraphs = []
    for para in root.iter(ns + "p"):
        text = "".join(node.text or "" for node in para.iter(ns + "t"))
        if normalize_text(text):
            paragraphs.append(normalize_text(text))
    return paragraphs


def json_texts(path: Path) -> list[tuple[str, str]]:
    data = json.loads(read_text(path))
    rows: list[tuple[str, str]] = []

    def walk(value: object, location: str) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                walk(child, f"{location}.{key}" if location else str(key))
        elif isinstance(value, list):
            for index, child in enumerate(value):
                walk(child, f"{location}[{index}]")
        elif isinstance(value, str) and normalize_text(value):
            rows.append((location, normalize_text(value)))

    walk(data, "")
    return rows


def xml_texts(path: Path) -> list[tuple[str, str]]:
    root = ET.fromstring(read_text(path))
    rows = []
    for element in root.iter():
        tag = element.tag.rsplit("}", 1)[-1].lower()
        if tag in {"p", "title", "caption"}:
            text = normalize_text(" ".join(element.itertext()))
            if text:
                rows.append((tag, text))
    return rows


def split_blocks(text: str) -> list[str]:
    text = normalize_text(text)
    if not text:
        return []
    blocks = re.split(r"\n\s*\n", text)
    if len(blocks) == 1 and len(text.splitlines()) > 12:
        # Text-only exports sometimes lose blank lines. Keep complete lines; never truncate.
        lines = text.splitlines()
        blocks, current = [], []
        for line in lines:
            current.append(line)
            if re.search(r"[.!?。！？]$", line.strip()) and len(" ".join(current)) > 500:
                blocks.append("\n".join(current))
                current = []
        if current:
            blocks.append("\n".join(current))
    return [normalize_text(block) for block in blocks if normalize_text(block)]


def clean_block(block: str) -> str:
    block = re.sub(r"(?<=[A-Za-z])-\n(?=[a-z])", "", block)
    lines = [line.strip() for line in block.splitlines() if line.strip()]
    if len(lines) > 1 and all("|" in line for line in lines):
        return "\n".join(lines)
    return re.sub(r"\s+", " ", " ".join(lines)).strip()


def block_kind(text: str) -> str:
    plain = text.lstrip("#").strip()
    if re.match(r"^#{1,6}\s+", text):
        return "heading"
    if re.match(r"^(?:abstract|摘要|introduction|conclusion|references|结论|引言|参考文献)\s*:?\s*$", plain, re.I):
        return "heading"
    if re.match(r"^\d+(?:\.\d+)*\.?\s+\S+", plain) and len(plain) < 180:
        return "heading"
    if re.match(r"^(?:fig(?:ure)?\.?|table)\s*[SIVX0-9]+[A-Za-z]?\s*[:.]", plain, re.I):
        return "caption"
    if re.match(r"^(?:图|表)\s*[SIVX0-9]+[A-Za-z]?\s*[:：.]", plain):
        return "caption"
    if "\n" in text and "|" in text:
        return "table"
    if re.match(r"^\[?\d{1,3}\]?\s+[A-Z][a-z]+", plain) and len(plain) < 1500:
        return "reference"
    return "body"


def split_long(text: str, max_chars: int) -> list[str]:
    if len(text) <= max_chars:
        return [text]
    sentences = re.split(r"(?<=[.!?。！？])\s+", text)
    pieces, current = [], ""
    for sentence in sentences:
        if len(sentence) > max_chars:
            if current:
                pieces.append(current)
                current = ""
            pieces.extend(sentence[i:i + max_chars] for i in range(0, len(sentence), max_chars))
        elif current and len(current) + len(sentence) + 1 > max_chars:
            pieces.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        pieces.append(current)
    return pieces


def build_paragraphs(paths: list[Path], input_dir: Path, warnings: list[str], max_chars: int) -> tuple[list[dict], list[dict]]:
    paragraphs: list[dict] = []
    sources: list[dict] = []
    section = ""
    for path in paths:
        try:
            if path.suffix.lower() == ".pdf":
                page_texts = pdf_page_texts(path, warnings)
                blocks_with_pages = [(page, block) for page, text in page_texts for block in split_blocks(text)]
            elif path.suffix.lower() == ".docx":
                blocks_with_pages = [(1, block) for block in docx_paragraphs(path)]
            elif path.suffix.lower() == ".json":
                blocks_with_pages = [(1, block) for _, block in json_texts(path)]
            elif path.suffix.lower() == ".xml":
                blocks_with_pages = [(1, block) for _, block in xml_texts(path)]
            else:
                text = read_text(path)
                if path.suffix.lower() in {".html", ".htm"}:
                    text = re.sub(r"<[^>]+>", " ", text)
                blocks_with_pages = [(1, block) for block in split_blocks(text)]
            try:
                relative = str(path.relative_to(input_dir))
            except ValueError:
                relative = str(path)
            sources.append({"path": relative, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                            "kind": path.suffix.lower().lstrip(".")})
            for page, raw_block in blocks_with_pages:
                block = clean_block(raw_block)
                if not block:
                    continue
                kind = block_kind(block)
                if kind == "heading":
                    section = block.lstrip("#").strip()
                for part_index, part in enumerate(split_long(block, max_chars)):
                    para_id = f"P{len(paragraphs) + 1:03d}"
                    paragraphs.append({
                        "para_id": para_id,
                        "source_path": relative,
                        "source_index": len(paragraphs),
                        "page": page,
                        "section": section,
                        "type": kind,
                        "continuation": part_index > 0,
                        "source_text": part,
                        "source_sha256": sha256_text(part),
                    })
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"{path.name}: extraction failed: {exc}")
    if not paragraphs:
        warnings.append("zero translation units produced; do not claim answered")
    return paragraphs, sources


def candidate_terms(paragraphs: list[dict]) -> list[dict]:
    counts: Counter[str] = Counter()
    first_seen: dict[str, str] = {}
    full_names: dict[str, str] = {}
    for para in paragraphs:
        text = para["source_text"]
        for match in re.finditer(r"([A-Z][A-Za-z0-9-]*(?:\s+[A-Za-z][A-Za-z0-9-]*){1,7})\s*\(([A-Z][A-Z0-9-]{1,9})\)", text):
            full_names[match.group(2)] = match.group(1).strip()
        for match in re.finditer(r"(?<![A-Za-z0-9])([A-Z][A-Z0-9-]{1,9})(?![A-Za-z0-9])", text):
            term = match.group(1)
            if term not in {"A", "I", "II", "III", "IV", "N", "P"}:
                counts[term] += 1
                first_seen.setdefault(term, para["para_id"])
    return [{"source_term": term, "english_full_name": full_names.get(term, ""),
             "count": counts[term], "first_seen": first_seen[term], "translation": "",
             "status": "candidate"} for term, _ in counts.most_common()]


def make_chunks(paragraphs: list[dict], max_chunk_chars: int) -> list[dict]:
    chunks, current, size = [], [], 0
    for para in paragraphs:
        length = len(para["source_text"])
        if current and size + length > max_chunk_chars:
            chunks.append(current)
            current, size = [], 0
        current.append(para)
        size += length
    if current:
        chunks.append(current)
    return [{"chunk_id": f"C{i + 1:03d}",
             "para_ids": [p["para_id"] for p in chunk],
             "context_before": chunk[0]["para_id"] if i == 0 else chunks[i - 1][-1]["para_id"],
             "estimated_source_tokens": max(1, sum(len(p["source_text"]) for p in chunk) // 4)}
            for i, chunk in enumerate(chunks)]


def atomic_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
        temp = Path(handle.name)
    temp.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="/input", type=Path)
    parser.add_argument("--out", default=Path("/app/work/segmented_doc.json"), type=Path)
    parser.add_argument("--max-chars", default=3500, type=int)
    parser.add_argument("--max-chunk-chars", default=7000, type=int)
    args = parser.parse_args()
    paths, case, warnings = discover_inputs(args.input)
    paragraphs, sources = build_paragraphs(paths, args.input, warnings, args.max_chars)
    data = {
        "schema_version": "source-grounded-translation/v1",
        "case_id": case.get("case_id") if isinstance(case, dict) else None,
        "sources": sources,
        "warnings": warnings,
        "candidate_terms": candidate_terms(paragraphs),
        "paragraphs": paragraphs,
        "chunks": make_chunks(paragraphs, args.max_chunk_chars),
        "completeness": {"source_files": len(sources), "translation_units": len(paragraphs),
                         "unreadable_or_failed_items": warnings},
    }
    atomic_json(args.out, data)
    print(json.dumps({"out": str(args.out), "sources": len(sources), "paragraphs": len(paragraphs),
                      "chunks": len(data["chunks"]), "candidate_terms": len(data["candidate_terms"]),
                      "warnings": len(warnings)}, ensure_ascii=False))
    return 0 if paragraphs else 3


if __name__ == "__main__":
    sys.exit(main())
