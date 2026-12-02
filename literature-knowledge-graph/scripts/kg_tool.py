#!/usr/bin/env python3
"""Deterministic assembly, alignment candidates, incremental diff and queries.

The Agent supplies evidence-backed nodes/edges in graph.work.json. This tool
never invents scientific content and never merges cross-paper candidates by
surface similarity alone.
"""
import argparse
import datetime as dt
import hashlib
import json
import re
import shlex
import sys
import unicodedata
from pathlib import Path

ENTITY_TYPES = {"researcher", "material", "method", "task", "metric", "conclusion"}
RELATION_TYPES = {"uses", "compares", "outperforms", "supports", "contradicts"}
ROLES = {"author_claim", "citation_attribution"}
STRENGTHS = {"direct", "indirect"}
DECISIONS = {"merge", "keep_separate", "undetermined"}
QUERY_TYPES = {"entity_lookup", "relation_query", "neighborhood", "cross_paper_alignment", "provenance", "conflict_query"}
ID_RE = re.compile(r"^[A-Za-z0-9_.:-]+$")


def utc_now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def read_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def stable_hash(value, length=12):
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:length]


def normalize_text(text):
    return " ".join(unicodedata.normalize("NFKC", str(text)).split())


def surface_key(text):
    return "".join(ch for ch in normalize_text(text).lower() if ch.isalnum())


def load_paragraphs(path):
    rows = []
    with open(path, "r", encoding="utf-8") as f:
        for line_no, line in enumerate(f, 1):
            if line.strip():
                row = json.loads(line)
                row["_line"] = line_no
                rows.append(row)
    return rows


def paragraph_index(rows):
    index = {}
    for row in rows:
        key = (row.get("source_id"), row.get("paragraph_id"))
        if key in index and normalize_text(index[key].get("text", "")) != normalize_text(row.get("text", "")):
            raise ValueError(f"Conflicting text for source/paragraph {key}")
        index[key] = row
    return index


def evidence_key(ev):
    return (ev.get("source_id"), ev.get("paragraph_id"), ev.get("quote"), ev.get("role"), ev.get("evidence_strength"))


def check_evidence(ev, index, context):
    if not isinstance(ev, dict):
        raise ValueError(f"{context}: evidence must be an object")
    for key in ("source_id", "paragraph_id", "quote", "role", "evidence_strength"):
        if not isinstance(ev.get(key), str) or not ev.get(key).strip():
            raise ValueError(f"{context}: evidence.{key} is required")
    if ev["role"] not in ROLES:
        raise ValueError(f"{context}: invalid role {ev['role']!r}")
    if ev["evidence_strength"] not in STRENGTHS:
        raise ValueError(f"{context}: invalid evidence_strength {ev['evidence_strength']!r}")
    if "..." in ev["quote"] or "…" in ev["quote"]:
        raise ValueError(f"{context}: ellipses are not allowed in evidence quotes; use a shorter contiguous quote")
    key = (ev["source_id"], ev["paragraph_id"])
    if key not in index:
        raise ValueError(f"{context}: source_id/paragraph_id {key} is absent from the normalized corpus")
    actual = normalize_text(index[key].get("text", ""))
    quote = normalize_text(ev["quote"])
    if quote not in actual:
        raise ValueError(f"{context}: quote is not a contiguous substring of {key}; locate the real paragraph instead of rewriting it")


def normalize_evidence(items, index, context):
    if not isinstance(items, list) or not items:
        raise ValueError(f"{context}: at least one evidence source is required")
    result, seen = [], set()
    for i, item in enumerate(items):
        check_evidence(item, index, f"{context}.sources[{i}]")
        ev = {k: item[k] for k in ("source_id", "paragraph_id", "quote", "role", "evidence_strength")}
        if ev.get("role") is None:
            raise ValueError(f"{context}: role missing")
        key = evidence_key(ev)
        if key not in seen:
            seen.add(key)
            result.append(ev)
    return result


def node_identity(node):
    canonical = node.get("canonical_name") or node.get("name") or ""
    return "|".join((node.get("type", ""), surface_key(canonical), surface_key(node.get("disambiguator", ""))))


def default_node_id(node):
    return "n_" + stable_hash(node_identity(node))


def default_edge_id(edge, source, target):
    identity = [edge.get("type"), source, target, normalize_text(edge.get("condition", "not_reported")), normalize_text(edge.get("claim_key", ""))]
    return "r_" + stable_hash(identity)


def resolve_node_ref(ref, nodes, context, merge_map=None):
    if merge_map and ref in merge_map:
        return merge_map[ref]
    if ref in nodes:
        return ref
    matches = []
    for nid, node in nodes.items():
        names = [node.get("name", ""), node.get("canonical_name", ""), node.get("identity_key", "")] + node.get("aliases", [])
        if any(ref == x or surface_key(ref) == surface_key(x) for x in names if x):
            matches.append(nid)
    if len(set(matches)) == 1:
        return matches[0]
    raise ValueError(f"{context}: node reference {ref!r} is unknown or ambiguous; use an exact stable node ID")


def merge_node(target, incoming):
    if target["identity_key"] != incoming["identity_key"]:
        raise ValueError(f"Node ID {target['id']} has conflicting identities")
    for key in ("aliases", "sources"):
        seen = {json.dumps(x, ensure_ascii=False, sort_keys=True) for x in target[key]}
        for value in incoming[key]:
            marker = json.dumps(value, ensure_ascii=False, sort_keys=True)
            if marker not in seen:
                target[key].append(value)
                seen.add(marker)
    for key in ("definition", "uncertainty"):
        values = [x for x in (target.get(key, ""), incoming.get(key, "")) if x]
        if len(set(values)) > 1:
            target.setdefault("definition_variants" if key == "definition" else "uncertainty_variants", [])
            variant_key = "definition_variants" if key == "definition" else "uncertainty_variants"
            for value in values:
                if value not in target[variant_key]:
                    target[variant_key].append(value)
    if target.get("attributes", {}) != incoming.get("attributes", {}):
        raise ValueError(f"Node {target['id']} has conflicting attributes; use disambiguator for different instances/observations")


def merge_explicit(target, absorbed):
    """Apply a reviewed cross-paper merge; target ID is preserved."""
    aliases = target.setdefault("aliases", [])
    for value in [absorbed.get("name", ""), absorbed.get("canonical_name", "")] + absorbed.get("aliases", []):
        if value and value not in aliases and value != target.get("canonical_name"):
            aliases.append(value)
    seen = {evidence_key(ev) for ev in target.get("sources", [])}
    for ev in absorbed.get("sources", []):
        if evidence_key(ev) not in seen:
            target.setdefault("sources", []).append(ev)
            seen.add(evidence_key(ev))
    target.setdefault("absorbed_ids", []).append(absorbed["id"])
    target["absorbed_ids"] = sorted(set(target["absorbed_ids"]))
    for key in ("definition", "uncertainty"):
        values = [x for x in (target.get(key, ""), absorbed.get(key, "")) if x]
        if len(set(values)) > 1:
            variant_key = "definition_variants" if key == "definition" else "uncertainty_variants"
            target.setdefault(variant_key, [])
            for value in values:
                if value not in target[variant_key]:
                    target[variant_key].append(value)
    if target.get("attributes", {}) and absorbed.get("attributes", {}) and target["attributes"] != absorbed["attributes"]:
        raise ValueError(f"Refused to merge conflicting attributes into {target['id']}; keep observations separate")


def assemble_graph(work, rows, decisions=None):
    index = paragraph_index(rows)
    if not isinstance(work, dict):
        raise ValueError("graph work file must be an object")
    nodes = {}
    identity_to_id = {}
    for i, raw in enumerate(work.get("nodes", [])):
        context = f"nodes[{i}]"
        if not isinstance(raw, dict):
            raise ValueError(f"{context}: must be an object")
        ntype = raw.get("type")
        if ntype not in ENTITY_TYPES:
            raise ValueError(f"{context}: invalid entity type {ntype!r}")
        if not raw.get("name"):
            raise ValueError(f"{context}: name is required")
        node = {
            "id": raw.get("id") or default_node_id(raw),
            "identity_key": raw.get("identity_key") or node_identity(raw),
            "type": ntype,
            "entity_level": raw.get("entity_level", "concept"),
            "name": raw["name"],
            "canonical_name": raw.get("canonical_name") or raw["name"],
            "aliases": list(dict.fromkeys(raw.get("aliases", []))),
            "disambiguator": raw.get("disambiguator", ""),
            "definition": raw.get("definition", ""),
            "attributes": raw.get("attributes", {}),
            "sources": normalize_evidence(raw.get("sources"), index, context),
            "uncertainty": raw.get("uncertainty", ""),
        }
        if not ID_RE.match(node["id"]):
            raise ValueError(f"{context}: invalid node ID {node['id']!r}")
        if node["entity_level"] not in {"concept", "instance"}:
            raise ValueError(f"{context}: entity_level must be concept or instance")
        if not any(ev["evidence_strength"] == "direct" for ev in node["sources"]):
            raise ValueError(f"{context}: a substantive node needs at least one direct evidence item")
        # Distinct candidate IDs may share a surface identity before review.
        # Only an explicit merge decision may later combine them.
        if node["id"] in nodes:
            merge_node(nodes[node["id"]], node)
        else:
            nodes[node["id"]] = node
            identity_to_id[node["identity_key"]] = node["id"]

    # Only explicit, evidence-backed merge decisions can change identity. The
    # target ID is normally the primary/baseline ID, preserving stable numbering.
    merge_map = {}
    for i, decision in enumerate(decisions or []):
        if decision.get("decision") != "merge":
            continue
        into = decision.get("into") or decision.get("candidate_a")
        absorb = decision.get("candidate_b") if into == decision.get("candidate_a") else decision.get("candidate_a")
        into = merge_map.get(into, into)
        absorb = merge_map.get(absorb, absorb)
        if into not in nodes or absorb not in nodes:
            raise ValueError(f"merge_decisions[{i}]: both candidate IDs must exist before merge; use into to name the preserved baseline ID")
        if into == absorb:
            continue
        merge_explicit(nodes[into], nodes[absorb])
        del nodes[absorb]
        merge_map[absorb] = into
        for key, value in list(merge_map.items()):
            if value == absorb:
                merge_map[key] = into

    edges = {}
    for i, raw in enumerate(work.get("edges", [])):
        context = f"edges[{i}]"
        if not isinstance(raw, dict):
            raise ValueError(f"{context}: must be an object")
        rtype = raw.get("type")
        if rtype not in RELATION_TYPES:
            raise ValueError(f"{context}: invalid relation type {rtype!r}")
        source = resolve_node_ref(raw.get("source", ""), nodes, context + ".source", merge_map)
        target = resolve_node_ref(raw.get("target", ""), nodes, context + ".target", merge_map)
        if source == target:
            raise ValueError(f"{context}: self-loop is not a literature relation")
        edge = {
            "id": raw.get("id") or default_edge_id(raw, source, target),
            "type": rtype,
            "source": source,
            "target": target,
            "direction": raw.get("direction") or f"{source} -> {target}",
            "condition": raw.get("condition") or "not_reported",
            "claim_key": raw.get("claim_key", ""),
            "attributes": raw.get("attributes", {}),
            "sources": normalize_evidence(raw.get("sources"), index, context),
            "negated": bool(raw.get("negated", False)),
            "uncertainty": raw.get("uncertainty", ""),
        }
        if not ID_RE.match(edge["id"]):
            raise ValueError(f"{context}: invalid edge ID {edge['id']!r}")
        if not any(ev["evidence_strength"] == "direct" and ev["role"] == "author_claim" for ev in edge["sources"]):
            raise ValueError(f"{context}: a relation needs direct author_claim evidence; co-occurrence/review/speculation belongs in rejected_relations")
        if edge["id"] in edges:
            old = edges[edge["id"]]
            identity_old = [old["type"], old["source"], old["target"], old["condition"], old["claim_key"], old["attributes"], old["negated"]]
            identity_new = [edge["type"], edge["source"], edge["target"], edge["condition"], edge["claim_key"], edge["attributes"], edge["negated"]]
            if identity_old != identity_new:
                raise ValueError(f"{context}: edge ID {edge['id']} collision; use claim_key for paper-specific values/conditions")
            seen = {evidence_key(ev) for ev in old["sources"]}
            for ev in edge["sources"]:
                if evidence_key(ev) not in seen:
                    old["sources"].append(ev)
                    seen.add(evidence_key(ev))
        else:
            edges[edge["id"]] = edge
    return {"nodes": [nodes[k] for k in sorted(nodes)], "edges": [edges[k] for k in sorted(edges)]}


def graph_of(value):
    return value.get("graph", value) if isinstance(value, dict) else {"nodes": [], "edges": []}


def graph_sha256(graph):
    raw = json.dumps(graph, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def all_evidence(graph):
    result, seen = [], set()
    for item in graph.get("nodes", []) + graph.get("edges", []):
        for ev in item.get("sources", []):
            key = evidence_key(ev)
            if key not in seen:
                seen.add(key)
                result.append(ev)
    return result


def candidate_surface_keys(node):
    values = [node.get("name", ""), node.get("canonical_name", "")] + node.get("aliases", [])
    keys = {surface_key(v): "surface" for v in values if surface_key(v)}
    # Full-name initialisms only create review candidates, never automatic merges.
    for value in values:
        words = re.findall(r"[A-Za-z0-9]+", normalize_text(value))
        if len(words) >= 2:
            initial = "".join(w[0].lower() for w in words)
            if len(initial) >= 2:
                keys.setdefault(initial, "initialism")
    return keys


def make_candidates(work, output):
    raw_nodes = work.get("nodes", [])
    nodes = []
    for i, node in enumerate(raw_nodes):
        nid = node.get("id") or default_node_id(node)
        source_ids = sorted({ev.get("source_id") for ev in node.get("sources", []) if ev.get("source_id")})
        nodes.append((nid, node, source_ids))
    candidates = []
    for i in range(len(nodes)):
        for j in range(i + 1, len(nodes)):
            id_a, a, sources_a = nodes[i]
            id_b, b, sources_b = nodes[j]
            if not sources_a or not sources_b or set(sources_a) == set(sources_b):
                continue
            keys_a, keys_b = candidate_surface_keys(a), candidate_surface_keys(b)
            shared = set(keys_a) & set(keys_b)
            if not shared:
                continue
            basis = sorted({"initialism" if keys_a[k] == keys_b[k] == "initialism" else "surface" for k in shared})
            candidates.append({
                "candidate_id": "c_" + stable_hash(sorted([id_a, id_b])),
                "candidate_a": id_a,
                "candidate_b": id_b,
                "name_a": a.get("name", ""),
                "name_b": b.get("name", ""),
                "source_ids_a": sources_a,
                "source_ids_b": sources_b,
                "match_basis": basis,
                "review_status": "pending",
                "note": "Surface similarity is only a review trigger, not merge evidence.",
            })
    candidates.sort(key=lambda c: c["candidate_id"])
    write_json(output, {"schema_version": "literature-kg/alignment-candidates-v1", "candidates": candidates})
    print(json.dumps({"candidates": len(candidates), "out": str(output), "auto_merged": 0}, ensure_ascii=False, indent=2))


def candidate_pair(text):
    return str(text).strip()


def review_candidates(candidate_doc, decisions):
    candidates = candidate_doc.get("candidates", []) if isinstance(candidate_doc, dict) else []
    decision_map = {}
    for d in decisions:
        pair = tuple(sorted((candidate_pair(d.get("candidate_a", "")), candidate_pair(d.get("candidate_b", "")))))
        decision_map[pair] = d
    reviewed = []
    for c in candidates:
        pair = tuple(sorted((c["candidate_a"], c["candidate_b"])))
        item = dict(c)
        if pair in decision_map:
            item["review_status"] = "reviewed"
            item["decision"] = decision_map[pair].get("decision")
        reviewed.append(item)
    return reviewed


def baseline_increment(baseline, graph, decisions, conflicts, notes):
    old_graph = graph_of(baseline)
    old_nodes = {n["id"] for n in old_graph.get("nodes", [])}
    old_edges = {e["id"] for e in old_graph.get("edges", [])}
    new_nodes = {n["id"] for n in graph.get("nodes", [])}
    new_edges = {e["id"] for e in graph.get("edges", [])}
    return {
        "added": sorted((new_nodes - old_nodes) | (new_edges - old_edges)),
        "preserved": sorted((new_nodes & old_nodes) | (new_edges & old_edges)),
        "removed": sorted((old_nodes - new_nodes) | (old_edges - new_edges)),
        "merged": [d for d in decisions if d.get("decision") == "merge"],
        "kept_separate": [d for d in decisions if d.get("decision") == "keep_separate"],
        "undetermined": [d for d in decisions if d.get("decision") == "undetermined"],
        "conflicts": conflicts,
        "baseline_graph_sha256": graph_sha256(old_graph),
        "final_graph_sha256": graph_sha256(graph),
        "notes": notes or "Deterministic primary-to-secondary diff; existing IDs must be preserved.",
    }


def apply_contract(result, case, answers):
    from prepare_materials import output_contract_fields
    fields = output_contract_fields(case)
    graph = result["graph"]
    safe_aliases = {
        "graph": graph,
        "knowledge_graph": graph,
        "knowledgeGraph": graph,
        "nodes": graph["nodes"],
        "edges": graph["edges"],
        "queries": result["queries"],
        "entity_alignment": result["entity_alignment"],
        "incremental_update": result["incremental_update"],
        "rejected_relations": result["rejected_relations"],
        "uncertainty": result["uncertainty"],
        "evidence": all_evidence(graph),
    }
    for field, value in safe_aliases.items():
        if field in fields:
            result[field] = value
    for field, value in answers.items():
        if field in {"graph", "queries", "case_id", "status"}:
            continue
        result[field] = value
    missing = []
    for field in fields:
        value = result.get(field)
        placeholder = isinstance(value, str) and ("REPLACE" in value or "PENDING" in value)
        if field not in result or value is None or placeholder:
            missing.append(field)
    result["contract_coverage"] = {
        "required_fields": fields,
        "covered": [f for f in fields if f not in missing],
        "missing": missing,
        "note": "Original field names are preserved. Unknown fields require evidence-backed contract_answers; null is not completion.",
    }


def assemble(args):
    work = read_json(args.work)
    case = read_json(args.case)
    rows = load_paragraphs(args.paragraphs)
    alignment = work.get("entity_alignment", {})
    decisions = alignment.get("merge_decisions", [])
    conflicts = alignment.get("conflicts", [])
    graph = assemble_graph(work, rows, decisions)
    for d in decisions:
        if d.get("decision") not in DECISIONS or not d.get("basis"):
            raise ValueError("Every merge decision needs candidate_a, candidate_b, decision and basis")
    candidate_doc = read_json(args.candidates) if args.candidates else {"candidates": []}
    reviewed = review_candidates(candidate_doc, decisions)
    baseline = read_json(args.baseline) if args.baseline else None
    if baseline:
        increment = baseline_increment(baseline, graph, decisions, conflicts, work.get("incremental_notes", ""))
    else:
        increment = {"added": [], "preserved": [], "removed": [], "merged": [], "kept_separate": [], "undetermined": [], "conflicts": conflicts, "final_graph_sha256": graph_sha256(graph), "notes": "No baseline supplied; this is not yet an incremental-update result."}
    queries = []
    if args.queries:
        query_doc = read_json(args.queries)
        queries = query_doc.get("queries", query_doc) if isinstance(query_doc, dict) else query_doc
    requested = work.get("requested_status", "partial")
    blockers = []
    if not graph["nodes"] or not graph["edges"]:
        blockers.append("graph is empty")
    if len(queries) < 3:
        blockers.append("fewer than three executed queries")
    if any(c.get("review_status") == "pending" for c in reviewed):
        blockers.append("unreviewed cross-paper alignment candidates")
    if increment.get("removed"):
        blockers.append("baseline IDs were removed or renumbered")
    result = {
        "case_id": str(case.get("case_id") or case.get("id") or ""),
        "status": requested if not blockers else "partial",
        "status_detail": work.get("status_detail") or ("; ".join(blockers) if blockers else "Assembled from evidence-backed work file; strict validation still required."),
        "graph": graph,
        "entity_alignment": {"candidates": reviewed, "merge_decisions": decisions, "conflicts": conflicts},
        "queries": queries,
        "incremental_update": increment,
        "rejected_relations": work.get("rejected_relations", []),
        "uncertainty": work.get("uncertainty", []),
        "change_log": work.get("change_log", []) + [{"time": utc_now(), "action": "assemble", "detail": f"Assembled {len(graph['nodes'])} nodes and {len(graph['edges'])} edges from verified paragraph evidence."}],
        "run_meta": {
            "schema_version": "literature-kg/result-v2",
            "assembled_at": utc_now(),
            "graph_sha256": graph_sha256(graph),
            "work_path": str(args.work),
            "paragraphs_path": str(args.paragraphs),
            "paragraph_count": len(rows),
            "query_input": str(args.queries) if args.queries else None,
            "baseline_path": str(args.baseline) if args.baseline else None,
            "blockers": blockers,
        },
    }
    if blockers:
        result["uncertainty"] = result["uncertainty"] + [{"item": "assembly", "kind": "missing", "detail": b} for b in blockers]
    apply_contract(result, case, work.get("contract_answers", {}))
    if result["contract_coverage"]["missing"]:
        result["status"] = "partial"
    write_json(args.out, result)
    print(json.dumps({"out": str(args.out), "nodes": len(graph["nodes"]), "edges": len(graph["edges"]), "queries": len(queries), "pending_candidates": sum(c.get("review_status") == "pending" for c in reviewed), "status": result["status"], "graph_sha256": graph_sha256(graph), "contract_missing": result["contract_coverage"]["missing"]}, ensure_ascii=False, indent=2))


def node_text(node):
    return " ".join([node.get("name", ""), node.get("canonical_name", "")] + node.get("aliases", []))


def match_node(ref, nodes):
    if not ref:
        return None
    if ref in nodes:
        return ref
    key = surface_key(ref)
    exact = [nid for nid, n in nodes.items() if key and key in {surface_key(x) for x in [n.get("name", ""), n.get("canonical_name", "")] + n.get("aliases", [])}]
    if len(exact) == 1:
        return exact[0]
    partial = [nid for nid, n in nodes.items() if key and key in surface_key(node_text(n))]
    return partial[0] if len(partial) == 1 else None


def execute_query(spec, graph, alignment):
    nodes = {n["id"]: n for n in graph.get("nodes", [])}
    edges = {e["id"]: e for e in graph.get("edges", [])}
    qtype = spec.get("query_type")
    if qtype not in QUERY_TYPES:
        raise ValueError(f"Unsupported query_type {qtype!r}")
    matched_nodes, matched_edges, extra, undetermined = set(), set(), {}, []
    if qtype == "entity_lookup":
        text = spec.get("text", "")
        key = surface_key(text)
        matched_nodes = {nid for nid, n in nodes.items() if key and key in surface_key(node_text(n))}
        matched_edges = {eid for eid, e in edges.items() if e["source"] in matched_nodes or e["target"] in matched_nodes}
        answer = f"实体查询 {text!r} 命中 {len(matched_nodes)} 个节点、{len(matched_edges)} 条关联边。"
    elif qtype == "relation_query":
        wanted = spec.get("relation") or spec.get("relation_type")
        source = match_node(spec.get("source", ""), nodes) if spec.get("source") else None
        target = match_node(spec.get("target", ""), nodes) if spec.get("target") else None
        condition = surface_key(spec.get("condition", ""))
        source_id = spec.get("source_id")
        for eid, e in edges.items():
            if wanted and e["type"] != wanted:
                continue
            if spec.get("source") and e["source"] != source:
                continue
            if spec.get("target") and e["target"] != target:
                continue
            if condition and condition not in surface_key(e.get("condition", "")):
                continue
            if source_id and not any(ev.get("source_id") == source_id for ev in e.get("sources", [])):
                continue
            matched_edges.add(eid)
            matched_nodes.update((e["source"], e["target"]))
        answer = f"关系查询命中 {len(matched_edges)} 条边、{len(matched_nodes)} 个端点节点。"
    elif qtype == "neighborhood":
        center = match_node(spec.get("center") or spec.get("text", ""), nodes)
        if center:
            matched_nodes.add(center)
            hops = max(1, min(int(spec.get("hops", 1)), 3))
            for _ in range(hops):
                for eid, e in edges.items():
                    if e["source"] in matched_nodes or e["target"] in matched_nodes:
                        matched_edges.add(eid)
                        matched_nodes.update((e["source"], e["target"]))
        answer = f"邻域查询返回 {len(matched_nodes)} 个节点、{len(matched_edges)} 条边。"
    elif qtype == "provenance":
        target = spec.get("target") or spec.get("id") or spec.get("text", "")
        if target in nodes:
            matched_nodes.add(target)
        elif target in edges:
            matched_edges.add(target)
            matched_nodes.update((edges[target]["source"], edges[target]["target"]))
        else:
            nid = match_node(target, nodes)
            if nid:
                matched_nodes.add(nid)
        count = sum(len(nodes[n].get("sources", [])) for n in matched_nodes) + sum(len(edges[e].get("sources", [])) for e in matched_edges)
        answer = f"证据溯源查询返回 {count} 条原文证据。"
    elif qtype == "cross_paper_alignment":
        text = surface_key(spec.get("text", ""))
        decisions = []
        for d in alignment.get("merge_decisions", []):
            hay = surface_key(json.dumps(d, ensure_ascii=False))
            if not text or text in hay:
                decisions.append(d)
        candidates = [c for c in alignment.get("candidates", []) if not text or text in surface_key(json.dumps(c, ensure_ascii=False))]
        extra = {"decisions": decisions, "candidates": candidates}
        undetermined = [f"{d.get('candidate_a')} / {d.get('candidate_b')}: {d.get('basis', '')}" for d in decisions if d.get("decision") == "undetermined"]
        answer = f"跨篇对齐查询返回 {len(decisions)} 条已复核决策、{len(candidates)} 条候选；未决 {len(undetermined)} 条。"
    else:  # conflict_query
        text = surface_key(spec.get("text", ""))
        conflicts = [c for c in alignment.get("conflicts", []) if not text or text in surface_key(json.dumps(c, ensure_ascii=False))]
        extra = {"conflicts": conflicts}
        answer = f"冲突查询返回 {len(conflicts)} 条记录；条件不同的数值不自动判定为矛盾。"

    if not matched_nodes and not matched_edges and not extra:
        undetermined.append("查询无匹配结果；这表示当前图中没有足够证据，不能据此断言原文不存在该对象或关系。")
    subgraph = {
        "nodes": [nodes[n] for n in sorted(matched_nodes)],
        "edges": [edges[e] for e in sorted(matched_edges)],
    }
    evidence, seen = [], set()
    for item in subgraph["nodes"] + subgraph["edges"]:
        for ev in item.get("sources", []):
            if evidence_key(ev) not in seen:
                seen.add(evidence_key(ev))
                evidence.append(ev)
    for collection in (extra.get("decisions", []), extra.get("conflicts", [])):
        for item in collection:
            for ev in item.get("evidence", []):
                if evidence_key(ev) not in seen:
                    seen.add(evidence_key(ev))
                    evidence.append(ev)
    result = {"nodes": sorted(matched_nodes), "edges": sorted(matched_edges), "answer": answer, "subgraph": subgraph, **extra}
    return result, evidence, undetermined


def run_queries(args):
    result_doc = read_json(args.graph)
    graph = graph_of(result_doc)
    query_doc = read_json(args.queries)
    specs = query_doc.get("queries", query_doc) if isinstance(query_doc, dict) else query_doc
    if not isinstance(specs, list):
        raise ValueError("queries file must be a list or {queries: [...]} object")
    outputs, ids = [], set()
    for i, spec in enumerate(specs):
        qid = spec.get("id") or f"q{i+1}"
        if qid in ids:
            raise ValueError(f"Duplicate query ID {qid}")
        ids.add(qid)
        result, evidence, undetermined = execute_query(spec, graph, result_doc.get("entity_alignment", {}))
        output = {
            "id": qid,
            "question": spec.get("question") or spec.get("text") or qid,
            "query_type": spec["query_type"],
            "query_spec": spec,
            "result": result,
            "evidence": evidence,
            "undetermined": undetermined,
            "execution": {
                "status": "executed",
                "engine": "kg_tool.py/deterministic-json-query-v1",
                "executed_at": utc_now(),
                "command": f"python3 {shlex.quote(str(Path(__file__).resolve()))} query --graph {shlex.quote(args.graph)} --queries {shlex.quote(args.queries)} --out {shlex.quote(args.out)}",
                "exit_code": 0,
                "graph_sha256": graph_sha256(graph),
                "query_spec_sha256": stable_hash(spec, 64),
            },
        }
        outputs.append(output)
    write_json(args.out, {"schema_version": "literature-kg/executed-queries-v1", "queries": outputs})
    print(json.dumps({"out": str(args.out), "executed": len(outputs), "query_ids": sorted(ids), "graph_sha256": graph_sha256(graph)}, ensure_ascii=False, indent=2))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="command", required=True)
    a = sub.add_parser("assemble", help="Validate evidence and assemble a result graph")
    a.add_argument("--case", required=True)
    a.add_argument("--paragraphs", required=True)
    a.add_argument("--work", required=True)
    a.add_argument("--out", required=True)
    a.add_argument("--baseline")
    a.add_argument("--candidates")
    a.add_argument("--queries", help="Previously executed queries JSON")
    a.set_defaults(func=assemble)
    c = sub.add_parser("candidates", help="Generate cross-paper review candidates without merging")
    c.add_argument("--work", required=True)
    c.add_argument("--out", required=True)
    c.set_defaults(func=lambda args: make_candidates(read_json(args.work), args.out))
    q = sub.add_parser("query", help="Actually execute queries against the final serialized graph")
    q.add_argument("--graph", required=True)
    q.add_argument("--queries", required=True)
    q.add_argument("--out", required=True)
    q.set_defaults(func=run_queries)
    args = ap.parse_args()
    try:
        args.func(args)
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
