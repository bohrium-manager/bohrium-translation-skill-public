#!/usr/bin/env python3
"""Normalize the two paper inputs and initialize an honest result skeleton.

Only the Python standard library is used. No paper content is inferred.
"""
import argparse
import datetime as dt
import hashlib
import json
import sys
import unicodedata
from pathlib import Path

SCHEMA_VERSION = "literature-kg/prepare-v2"
ID_KEYS = ("paragraph_id", "jats_id", "paragraphId", "pid", "p_id", "xml:id", "id")
TEXT_KEYS = ("text", "paragraph_text", "content", "body_text", "value", "#text")
ROOT_META_KEYS = ("doi", "DOI", "title", "authors", "license", "source_hash", "sha256")


def utc_now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def read_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_jsonl(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def find_named(input_dir, filename):
    matches = sorted(p for p in Path(input_dir).rglob(filename) if p.is_file())
    return matches[0] if matches else None


def normalize_space(text):
    return " ".join(unicodedata.normalize("NFKC", str(text)).split())


def coerce_text(value):
    """Return literal text only for text-shaped values; never concatenate paragraphs."""
    if isinstance(value, str):
        return value
    if isinstance(value, list) and all(isinstance(x, str) for x in value):
        return "".join(value)
    if isinstance(value, dict):
        for key in ("text", "#text", "value"):
            if key in value:
                return coerce_text(value[key])
    return None


def paragraph_rows(root):
    """Find actual paragraph objects with both a source ID and literal text."""
    found = []

    def visit(value, json_path):
        if isinstance(value, dict):
            pid = next((value[k] for k in ID_KEYS if isinstance(value.get(k), (str, int))), None)
            text = None
            for key in TEXT_KEYS:
                if key in value:
                    text = coerce_text(value[key])
                    if text is not None:
                        break
            if pid is not None and text is not None and normalize_space(text):
                found.append({
                    "paragraph_id": str(pid),
                    "text": text,
                    "json_path": json_path,
                    "section": value.get("section") or value.get("section_title") or None,
                })
                # A paragraph's inline children are not independent paragraphs.
                return
            for key, child in value.items():
                visit(child, f"{json_path}.{key}")
        elif isinstance(value, list):
            for i, child in enumerate(value):
                visit(child, f"{json_path}[{i}]")

    visit(root, "$")
    rows, seen = [], {}
    conflicts = []
    for row in found:
        pid = row["paragraph_id"]
        normalized = normalize_space(row["text"])
        if pid in seen:
            if seen[pid] != normalized:
                conflicts.append({"paragraph_id": pid, "issue": "same ID has different text", "json_path": row["json_path"]})
            continue
        seen[pid] = normalized
        rows.append(row)
    return rows, conflicts


def root_metadata(root):
    if not isinstance(root, dict):
        return {}
    return {k: root[k] for k in ROOT_META_KEYS if k in root}


def contract_field_name(item):
    if isinstance(item, str):
        return item
    if isinstance(item, dict):
        for key in ("name", "key", "field", "path", "id"):
            if isinstance(item.get(key), str):
                return item[key]
    return None


def output_contract_fields(case):
    """Support list, {fields: ...}, JSON-schema-like properties, and plain mappings."""
    contract = case.get("output_contract") if isinstance(case, dict) else None
    if contract is None:
        return []
    if isinstance(contract, list):
        return [x for x in (contract_field_name(v) for v in contract) if x]
    if isinstance(contract, dict):
        if "fields" in contract:
            fields = contract["fields"]
            if isinstance(fields, list):
                return [x for x in (contract_field_name(v) for v in fields) if x]
            if isinstance(fields, dict):
                return list(fields.keys())
        if isinstance(contract.get("properties"), dict):
            return list(contract["properties"].keys())
        metadata = {"description", "title", "type", "required", "additionalProperties", "$schema", "$id"}
        return [k for k in contract.keys() if k not in metadata]
    if isinstance(contract, str):
        return [contract]
    return []


def initial_result(case, fields, limitations):
    case_id = ""
    if isinstance(case, dict):
        case_id = str(case.get("case_id") or case.get("id") or "")
    result = {
        "case_id": case_id,
        "status": "partial",
        "status_detail": "Initialized from actual inputs; entity and relation extraction is pending.",
        "graph": {"nodes": [], "edges": []},
        "entity_alignment": {"candidates": [], "merge_decisions": [], "conflicts": []},
        "queries": [],
        "incremental_update": {"added": [], "preserved": [], "removed": [], "merged": [], "kept_separate": [], "undetermined": [], "conflicts": [], "notes": "Pending primary-to-secondary update."},
        "rejected_relations": [],
        "uncertainty": [{"item": "extraction", "kind": "missing", "detail": "No graph content has been extracted yet."}],
        "change_log": [{"time": utc_now(), "action": "prepare", "detail": "Created partial result from actual input files."}],
        "contract_answers": {},
    }
    for field in fields:
        if field not in result:
            result[field] = None
    result["contract_coverage"] = {
        "required_fields": fields,
        "covered": [f for f in fields if result.get(f) is not None],
        "missing": [f for f in fields if result.get(f) is None],
        "note": "Unknown contract fields stay null until the Agent supplies evidence-backed contract_answers.",
    }
    result["run_meta"] = {"schema_version": SCHEMA_VERSION, "generated_at": utc_now(), "limitations": limitations}
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", required=True, help="Directory containing case.json and material files")
    ap.add_argument("--work", required=True, help="Writable working directory")
    ap.add_argument("--out", required=True, help="Final output directory")
    args = ap.parse_args()
    input_dir, work, out = Path(args.input), Path(args.work), Path(args.out)
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)

    case_path = find_named(input_dir, "case.json")
    case, case_error = {}, None
    if case_path:
        try:
            case = read_json(case_path)
        except Exception as exc:
            case_error = f"Cannot parse {case_path}: {exc}"
    else:
        case_error = "case.json not found"
    fields = output_contract_fields(case)
    limitations = [case_error] if case_error else []
    result = initial_result(case, fields, limitations)

    file_rows = []
    for path in sorted(p for p in input_dir.rglob("*") if p.is_file()):
        file_rows.append({"path": str(path), "sha256": sha256_file(path), "bytes": path.stat().st_size})

    sources, all_rows, conflicts = [], [], []
    for source_id, filename, role in (
        ("primary", "primary-material.json", "original"),
        ("secondary", "secondary-material.json", "incremental"),
    ):
        path = find_named(input_dir, filename)
        if not path:
            limitations.append(f"Missing required material: {filename}")
            sources.append({"source_id": source_id, "role": role, "status": "missing", "paragraph_count": 0})
            continue
        try:
            root = read_json(path)
            rows, row_conflicts = paragraph_rows(root)
            conflicts.extend({"source_id": source_id, **c} for c in row_conflicts)
            if not rows:
                limitations.append(f"No paragraph objects with both JATS ID and text found in {filename}; inspect its real structure before extraction.")
            for order, row in enumerate(rows, 1):
                all_rows.append({"source_id": source_id, "order": order, **row})
            metadata = root_metadata(root)
            if source_id == "primary" and isinstance(case, dict):
                # Case-level root DOI/title/authors are scoped to the first paper only.
                for key in ROOT_META_KEYS:
                    if key in case:
                        metadata.setdefault(key, case[key])
            sources.append({
                "source_id": source_id,
                "role": role,
                "status": "loaded" if rows else "unparsed",
                "material_path": str(path),
                "material_sha256": sha256_file(path),
                "root_metadata": metadata,
                "paragraph_count": len(rows),
                "metadata_scope": "This material's own root only; no root DOI/title/authors copied from the other paper.",
            })
        except Exception as exc:
            limitations.append(f"Cannot parse {filename}: {exc}")
            sources.append({"source_id": source_id, "role": role, "status": "unparsed", "paragraph_count": 0})

    manifest_path = find_named(input_dir, "corpus-manifest.json")
    manifest_info = None
    manifest = None
    if manifest_path:
        try:
            manifest = read_json(manifest_path)
            manifest_info = {"path": str(manifest_path), "sha256": sha256_file(manifest_path), "content": manifest}
        except Exception as exc:
            limitations.append(f"Cannot parse corpus-manifest.json: {exc}")
    else:
        limitations.append("corpus-manifest.json not found; source licenses/declared hashes remain unverified.")

    declared_hash_checks = []
    if isinstance(manifest, dict):
        documents = next((manifest[k] for k in ("documents", "papers", "sources", "items") if isinstance(manifest.get(k), list)), [])
        for doc in documents:
            if not isinstance(doc, dict):
                continue
            sid = doc.get("source_id") or doc.get("id")
            declared = doc.get("source_hash") or doc.get("sha256")
            source = next((s for s in sources if s["source_id"] == sid), None)
            if sid and declared and source and source.get("material_sha256"):
                match = str(declared).lower() == source["material_sha256"].lower()
                declared_hash_checks.append({"source_id": sid, "declared_sha256": declared, "actual_sha256": source["material_sha256"], "match": match})
                if not match:
                    conflicts.append({"source_id": sid, "issue": "manifest source hash differs from actual input file"})

    write_jsonl(work / "paragraphs.jsonl", all_rows)
    write_json(work / "sources.json", {
        "schema_version": SCHEMA_VERSION,
        "sources": sources,
        "manifest": manifest_info,
        "declared_hash_checks": declared_hash_checks,
        "paragraph_id_conflicts": conflicts,
        "note": "paragraph_id values are source JATS locators, never PDF page numbers.",
    })
    write_json(work / "contract.json", {"fields": fields, "raw": case.get("output_contract") if isinstance(case, dict) else None})

    result["run_meta"].update({
        "case_path": str(case_path) if case_path else None,
        "input_files": file_rows,
        "sources": sources,
        "manifest_sha256": manifest_info["sha256"] if manifest_info else None,
        "declared_hash_checks": declared_hash_checks,
        "paragraph_count": len(all_rows),
        "paragraph_id_conflicts": conflicts,
        "skill_dir_expected": "/skills/weekly-skill",
    })
    result["uncertainty"].extend({"item": "input", "kind": "missing", "detail": x} for x in limitations if x)
    if conflicts:
        result["uncertainty"].extend({"item": "paragraph_id", "kind": "value", "detail": json.dumps(c, ensure_ascii=False)} for c in conflicts)
    result["status_detail"] = "Materials normalized; extraction pending. " + ("; ".join(x for x in limitations if x) if any(limitations) else "No input normalization errors.")
    write_json(out / "result.json", result)

    summary = {
        "status": "partial",
        "case_id": result["case_id"],
        "contract_fields": fields,
        "paragraphs": len(all_rows),
        "sources": [{"source_id": s["source_id"], "status": s["status"], "paragraphs": s["paragraph_count"]} for s in sources],
        "limitations": [x for x in limitations if x],
        "paragraphs_path": str(work / "paragraphs.jsonl"),
        "result_skeleton": str(out / "result.json"),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 2 if any(x and ("Missing required material" in x or "No paragraph objects" in x or "Cannot parse" in x) for x in limitations) else 0


if __name__ == "__main__":
    sys.exit(main())
