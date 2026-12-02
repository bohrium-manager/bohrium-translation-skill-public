#!/usr/bin/env python3
"""Independent structural, evidence, contract, query and artifact validation.

Example:
  python3 validate_result.py --case /input/case.json \
    --paragraphs /app/work/paragraphs.jsonl --result /app/output/result.json \
    --baseline /app/work/primary-result.json --check-files --strict
"""
import argparse
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from kg_tool import (
    DECISIONS, ENTITY_TYPES, QUERY_TYPES, RELATION_TYPES, ROLES, STRENGTHS,
    check_evidence, evidence_key, graph_of, graph_sha256, load_paragraphs,
    normalize_text, paragraph_index, read_json, write_json,
)
from prepare_materials import output_contract_fields

NUMBER_RE = re.compile(r"[+-]?(?:\d+\.\d+|\d+|\.\d+)(?:[eE][+-]?\d+)?%?")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def validate_file(path, errors, warnings):
    p = Path(path)
    if not p.is_absolute():
        return
    if not p.is_file():
        errors.append(f"artifact missing: {p}")
        return
    if p.stat().st_size == 0:
        errors.append(f"artifact empty: {p}")
        return
    try:
        suffix = p.suffix.lower()
        if suffix == ".png" and not p.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"):
            errors.append(f"not a real PNG: {p}")
        elif suffix == ".pdf" and not p.read_bytes().startswith(b"%PDF"):
            errors.append(f"not a real PDF: {p}")
        elif suffix == ".graphml":
            ET.parse(p)
        elif suffix == ".json":
            read_json(p)
        elif suffix == ".mmd" and not p.read_text(encoding="utf-8").lstrip().startswith("graph"):
            errors.append(f"not a Mermaid graph: {p}")
    except Exception as exc:
        errors.append(f"artifact unreadable {p}: {exc}")


def numeric_strings(value):
    if isinstance(value, dict):
        for v in value.values():
            yield from numeric_strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from numeric_strings(v)
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        yield str(value)
    elif isinstance(value, str):
        yield from NUMBER_RE.findall(value)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--result", required=True)
    ap.add_argument("--case", required=True)
    ap.add_argument("--paragraphs", required=True)
    ap.add_argument("--baseline")
    ap.add_argument("--check-files", action="store_true")
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--report")
    args = ap.parse_args()
    errors, warnings = [], []
    result_path = Path(args.result)
    report_path = Path(args.report) if args.report else result_path.parent / "validation-report.json"

    try:
        result = read_json(result_path)
        case = read_json(args.case)
        rows = load_paragraphs(args.paragraphs)
        index = paragraph_index(rows)
    except Exception as exc:
        print(f"FATAL: cannot read validation inputs: {exc}", file=sys.stderr)
        return 2
    if not isinstance(result, dict):
        print("FATAL: result must be an object", file=sys.stderr)
        return 2

    expected_case_id = str(case.get("case_id") or case.get("id") or "")
    if not result.get("case_id"):
        errors.append("case_id missing")
    elif expected_case_id and result["case_id"] != expected_case_id:
        errors.append(f"case_id mismatch: result={result['case_id']!r}, case={expected_case_id!r}")
    if result.get("status") not in {"success", "success_with_warnings", "partial", "undetermined", "unable", "refused", "failed"}:
        errors.append(f"invalid or missing status {result.get('status')!r}")

    graph = result.get("graph")
    if not isinstance(graph, dict):
        errors.append("graph must be an object")
        graph = {"nodes": [], "edges": []}
    nodes = graph.get("nodes", [])
    edges = graph.get("edges", [])
    if not isinstance(nodes, list) or not isinstance(edges, list):
        errors.append("graph.nodes and graph.edges must be arrays")
        nodes, edges = [], []
    if not nodes:
        errors.append("graph has no nodes")
    if not edges:
        errors.append("graph has no edges")

    node_ids, edge_ids = set(), set()
    evidence_seen = 0

    def verify_evidence(ev, path, relation=False):
        nonlocal evidence_seen
        evidence_seen += 1
        try:
            check_evidence(ev, index, path)
        except Exception as exc:
            detail = str(exc)
            if isinstance(ev, dict) and ev.get("quote"):
                quote = normalize_text(ev["quote"])
                elsewhere = [(r.get("source_id"), r.get("paragraph_id")) for r in rows if quote and quote in normalize_text(r.get("text", ""))]
                if elsewhere:
                    detail += f"; quote actually occurs at {elsewhere[:5]}"
            errors.append(detail)
            return
        if ev["role"] not in ROLES:
            errors.append(f"{path}: invalid role")
        if ev["evidence_strength"] not in STRENGTHS:
            errors.append(f"{path}: invalid evidence_strength")
        if relation and not (ev["role"] == "author_claim" and ev["evidence_strength"] == "direct"):
            # Additional indirect/citation sources may be retained, but cannot be the sole support.
            warnings.append(f"{path}: non-primary relation evidence retained; ensure another direct author_claim source exists")

    for i, node in enumerate(nodes):
        path = f"graph.nodes[{i}]"
        if not isinstance(node, dict):
            errors.append(f"{path}: must be object"); continue
        nid = node.get("id")
        if not nid:
            errors.append(f"{path}: id missing")
        elif nid in node_ids:
            errors.append(f"{path}: duplicate id {nid}")
        else:
            node_ids.add(nid)
        if node.get("type") not in ENTITY_TYPES:
            errors.append(f"{path}: invalid type {node.get('type')!r}")
        if not node.get("name"):
            errors.append(f"{path}: name missing")
        sources = node.get("sources")
        if not isinstance(sources, list) or not sources:
            errors.append(f"{path}: sources required")
            sources = []
        for j, ev in enumerate(sources):
            verify_evidence(ev, f"{path}.sources[{j}]")
        if sources and not any(isinstance(ev, dict) and ev.get("evidence_strength") == "direct" for ev in sources):
            errors.append(f"{path}: at least one direct source required")
        quotes = " ".join(ev.get("quote", "") for ev in sources if isinstance(ev, dict))
        for number in numeric_strings(node.get("attributes", {})):
            if normalize_text(number) not in normalize_text(quotes):
                errors.append(f"{path}: numeric attribute {number!r} is absent from supporting quotes")

    for i, edge in enumerate(edges):
        path = f"graph.edges[{i}]"
        if not isinstance(edge, dict):
            errors.append(f"{path}: must be object"); continue
        eid = edge.get("id")
        if not eid:
            errors.append(f"{path}: id missing")
        elif eid in edge_ids:
            errors.append(f"{path}: duplicate id {eid}")
        else:
            edge_ids.add(eid)
        if edge.get("type") not in RELATION_TYPES:
            errors.append(f"{path}: invalid type {edge.get('type')!r}")
        for end in ("source", "target"):
            if edge.get(end) not in node_ids:
                errors.append(f"{path}: {end} references unknown node {edge.get(end)!r}")
        if not edge.get("condition"):
            errors.append(f"{path}: condition required; use not_reported when absent")
        sources = edge.get("sources")
        if not isinstance(sources, list) or not sources:
            errors.append(f"{path}: sources required")
            sources = []
        for j, ev in enumerate(sources):
            verify_evidence(ev, f"{path}.sources[{j}]", relation=True)
        if sources and not any(isinstance(ev, dict) and ev.get("role") == "author_claim" and ev.get("evidence_strength") == "direct" for ev in sources):
            errors.append(f"{path}: relation needs direct author_claim evidence")
        quotes = " ".join(ev.get("quote", "") for ev in sources if isinstance(ev, dict))
        for number in numeric_strings(edge.get("attributes", {})):
            if normalize_text(number) not in normalize_text(quotes):
                errors.append(f"{path}: numeric attribute {number!r} is absent from supporting quotes")

    alignment = result.get("entity_alignment", {})
    candidates = alignment.get("candidates", []) if isinstance(alignment, dict) else []
    decisions = alignment.get("merge_decisions", []) if isinstance(alignment, dict) else []
    conflicts = alignment.get("conflicts", []) if isinstance(alignment, dict) else []
    for i, candidate in enumerate(candidates):
        if candidate.get("review_status") != "reviewed":
            errors.append(f"entity_alignment.candidates[{i}] is still pending")
    for i, decision in enumerate(decisions):
        path = f"entity_alignment.merge_decisions[{i}]"
        if decision.get("decision") not in DECISIONS or not decision.get("basis"):
            errors.append(f"{path}: decision and basis required")
        evidence = decision.get("evidence", [])
        if len({ev.get("source_id") for ev in evidence if isinstance(ev, dict)}) < 2:
            errors.append(f"{path}: cross-paper decision needs two-sided evidence from distinct source_ids")
        for j, ev in enumerate(evidence):
            verify_evidence(ev, f"{path}.evidence[{j}]")
    for i, conflict in enumerate(conflicts):
        path = f"entity_alignment.conflicts[{i}]"
        if not conflict.get("issue"):
            errors.append(f"{path}: issue required")
        for j, ev in enumerate(conflict.get("evidence", [])):
            verify_evidence(ev, f"{path}.evidence[{j}]")

    queries = result.get("queries", [])
    query_ids, query_types = set(), set()
    if not isinstance(queries, list) or len(queries) < 3:
        errors.append("at least three executed queries are required")
        queries = queries if isinstance(queries, list) else []
    current_graph_hash = graph_sha256(graph)
    for i, query in enumerate(queries):
        path = f"queries[{i}]"
        qid = query.get("id")
        if not qid or qid in query_ids:
            errors.append(f"{path}: missing or duplicate id")
        query_ids.add(qid)
        query_types.add(query.get("query_type"))
        if query.get("query_type") not in QUERY_TYPES:
            errors.append(f"{path}: invalid query_type")
        if not query.get("question") or not isinstance(query.get("result"), dict) or not query["result"].get("answer"):
            errors.append(f"{path}: question, result and answer required")
        execution = query.get("execution", {})
        if execution.get("status") != "executed" or execution.get("exit_code") != 0:
            errors.append(f"{path}: no successful execution receipt")
        if execution.get("graph_sha256") != current_graph_hash:
            errors.append(f"{path}: query was not executed against the final graph hash")
        qresult = query.get("result", {})
        for nid in qresult.get("nodes", []):
            if nid not in node_ids:
                errors.append(f"{path}: result references unknown node {nid}")
        for eid in qresult.get("edges", []):
            if eid not in edge_ids:
                errors.append(f"{path}: result references unknown edge {eid}")
        for j, ev in enumerate(query.get("evidence", [])):
            verify_evidence(ev, f"{path}.evidence[{j}]")
    for required in ("entity_lookup", "relation_query", "cross_paper_alignment"):
        if required not in query_types:
            errors.append(f"required query type missing: {required}")

    fields = output_contract_fields(case)
    missing = []
    for field in fields:
        value = result.get(field)
        if field not in result or value is None or (isinstance(value, str) and ("REPLACE" in value or "PENDING" in value)):
            missing.append(field)
    if missing:
        errors.append(f"output_contract fields missing/unresolved: {missing}")
    coverage = result.get("contract_coverage", {})
    if coverage.get("missing") and set(coverage["missing"]) != set(missing):
        warnings.append("contract_coverage.missing is stale; rerun assembly")

    increment = result.get("incremental_update", {})
    if increment.get("removed"):
        errors.append(f"incremental update removed/renumbered baseline IDs: {increment['removed']}")
    if args.baseline:
        baseline = read_json(args.baseline)
        old_graph = graph_of(baseline)
        if increment.get("baseline_graph_sha256") != graph_sha256(old_graph):
            errors.append("baseline_graph_sha256 does not match supplied baseline")
        final_ids = node_ids | edge_ids
        old_ids = {n.get("id") for n in old_graph.get("nodes", [])} | {e.get("id") for e in old_graph.get("edges", [])}
        if not old_ids.issubset(final_ids):
            errors.append(f"baseline IDs absent from final graph: {sorted(old_ids - final_ids)}")

    if args.check_files:
        artifacts = result.get("artifacts", {})
        paths = []
        def collect(value):
            if isinstance(value, dict):
                for k, v in value.items():
                    if k in {"path", "png", "pdf", "svg", "manifest"} and isinstance(v, str):
                        paths.append(v)
                    else:
                        collect(v)
            elif isinstance(value, list):
                for v in value:
                    collect(v)
        collect(artifacts)
        for path in sorted(set(paths)):
            validate_file(path, errors, warnings)

        def check_hash_records(value, context="artifacts"):
            if isinstance(value, dict):
                if isinstance(value.get("path"), str) and isinstance(value.get("sha256"), str):
                    p = Path(value["path"])
                    if p.is_file():
                        actual = sha256_file(p)
                        if actual != value["sha256"]:
                            errors.append(f"{context}: sha256 mismatch for {p}")
                for key, child in value.items():
                    check_hash_records(child, f"{context}.{key}")
            elif isinstance(value, list):
                for i, child in enumerate(value):
                    check_hash_records(child, f"{context}[{i}]")
        check_hash_records(artifacts)
        # Export and preview manifests contain their own file-hash records.
        manifest_records = []
        if isinstance(artifacts, dict):
            export_ref = artifacts.get("export_manifest", {})
            if isinstance(export_ref, dict) and export_ref.get("path") and Path(export_ref["path"]).is_file():
                manifest_records.append(("export", read_json(export_ref["path"])))
            preview_ref = artifacts.get("preview", {})
            if isinstance(preview_ref, dict) and preview_ref.get("manifest") and Path(preview_ref["manifest"]).is_file():
                manifest_records.append(("preview", read_json(preview_ref["manifest"])))
        for name, manifest in manifest_records:
            if manifest.get("graph_sha256") != current_graph_hash:
                errors.append(f"{name} manifest graph hash differs from final graph")
            check_hash_records(manifest.get("files", {}), f"{name}_manifest.files")

        preview = artifacts.get("preview", {}) if isinstance(artifacts, dict) else {}
        if preview.get("status") == "rendered":
            if not preview.get("png") or not preview.get("pdf"):
                errors.append("rendered preview must name real PNG and PDF files")
            manifest_path = preview.get("manifest")
            if manifest_path and Path(manifest_path).is_file():
                manifest = read_json(manifest_path)
                if manifest.get("graph_sha256") != current_graph_hash:
                    errors.append("preview was not rendered from the final graph")
        else:
            warnings.append("no verified rendered preview; retain editable sources and state the renderer limitation")

    if errors and result.get("status") in {"success", "success_with_warnings"}:
        errors.append("success status is inconsistent with validation errors")

    report = {
        "schema_version": "literature-kg/validation-v2",
        "result": str(result_path),
        "strict": args.strict,
        "valid": not errors,
        "counts": {"nodes": len(nodes), "edges": len(edges), "queries": len(queries), "evidence_checked": evidence_seen, "errors": len(errors), "warnings": len(warnings)},
        "errors": errors,
        "warnings": warnings,
        "graph_sha256": current_graph_hash,
    }
    write_json(report_path, report)
    for item in warnings:
        print("[WARN]", item)
    for item in errors:
        print("[FAIL]", item)
    print(json.dumps(report["counts"], ensure_ascii=False))
    print("report:", report_path)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
