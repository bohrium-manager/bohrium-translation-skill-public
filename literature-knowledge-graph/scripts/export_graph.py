#!/usr/bin/env python3
"""Export the final result graph as JSON, Mermaid and lossless-evidence GraphML."""
import argparse
import datetime as dt
import hashlib
import html
import json
from pathlib import Path

from kg_tool import graph_sha256, read_json, write_json


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def write_text(path, text):
    Path(path).write_text(text, encoding="utf-8")


def mermaid_name(node):
    value = node.get("name") or node.get("canonical_name") or node["id"]
    return value.replace('"', "'").replace("[", "(").replace("]", ")").replace("{", "(").replace("}", ")")


def to_mermaid(graph):
    lines = ["graph LR"]
    for node in graph.get("nodes", []):
        lines.append(f'  {node["id"]}["{mermaid_name(node)}"]')
    for edge in graph.get("edges", []):
        label = edge.get("type", "relation") + (" [negated]" if edge.get("negated") else "")
        lines.append(f'  {edge["source"]} -->|{label}| {edge["target"]}')
    return "\n".join(lines) + "\n"


def to_graphml(graph):
    def esc(value):
        return html.escape(str(value if value is not None else ""))

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<graphml xmlns="http://graphml.graphdrawing.org/xmlns">',
        '  <key id="label" for="node" attr.name="label" attr.type="string"/>',
        '  <key id="edge_label" for="edge" attr.name="label" attr.type="string"/>',
        '  <key id="type" for="all" attr.name="type" attr.type="string"/>',
        '  <key id="condition" for="edge" attr.name="condition" attr.type="string"/>',
        '  <key id="negated" for="edge" attr.name="negated" attr.type="string"/>',
        '  <key id="evidence_json" for="all" attr.name="evidence_json" attr.type="string"/>',
        '  <key id="absorbed_ids" for="node" attr.name="absorbed_ids" attr.type="string"/>',
        '  <graph id="literature-kg" edgedefault="directed">',
    ]
    for node in graph.get("nodes", []):
        evidence = json.dumps(node.get("sources", []), ensure_ascii=False)
        lines.extend([
            f'    <node id="{esc(node["id"])}">',
            f'      <data key="label">{esc(node.get("name"))}</data>',
            f'      <data key="type">{esc(node.get("type"))}</data>',
            f'      <data key="evidence_json">{esc(evidence)}</data>',
            f'      <data key="absorbed_ids">{esc(json.dumps(node.get("absorbed_ids", []), ensure_ascii=False))}</data>',
            '    </node>',
        ])
    for edge in graph.get("edges", []):
        evidence = json.dumps(edge.get("sources", []), ensure_ascii=False)
        lines.extend([
            f'    <edge id="{esc(edge["id"])}" source="{esc(edge["source"])}" target="{esc(edge["target"])}">',
            f'      <data key="edge_label">{esc(edge.get("type"))}</data>',
            f'      <data key="type">{esc(edge.get("type"))}</data>',
            f'      <data key="condition">{esc(edge.get("condition"))}</data>',
            f'      <data key="negated">{esc(str(bool(edge.get("negated"))).lower())}</data>',
            f'      <data key="evidence_json">{esc(evidence)}</data>',
            '    </edge>',
        ])
    lines.extend(['  </graph>', '</graphml>'])
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--result", required=True, help="Final result.json; its artifact index is updated")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    result_path = Path(args.result)
    result = read_json(result_path)
    graph = result["graph"]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    graph_path = out / "graph.json"
    mmd_path = out / "graph.mmd"
    graphml_path = out / "graph.graphml"
    write_json(graph_path, graph)
    write_text(mmd_path, to_mermaid(graph))
    write_text(graphml_path, to_graphml(graph))
    files = [graph_path, mmd_path, graphml_path]
    manifest_path = out / "export-manifest.json"
    manifest = {
        "schema_version": "literature-kg/export-v2",
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "graph_sha256": graph_sha256(graph),
        "files": [{"path": str(p), "bytes": p.stat().st_size, "sha256": sha256_file(p)} for p in files],
        "evidence_preservation": "GraphML evidence_json contains every source item, not only sources[0].",
    }
    write_json(manifest_path, manifest)
    result.setdefault("artifacts", {}).update({
        "graph_json": {"path": str(graph_path), "sha256": sha256_file(graph_path)},
        "graph_mmd": {"path": str(mmd_path), "sha256": sha256_file(mmd_path)},
        "graph_graphml": {"path": str(graphml_path), "sha256": sha256_file(graphml_path)},
        "export_manifest": {"path": str(manifest_path), "sha256": sha256_file(manifest_path)},
    })
    result.setdefault("change_log", []).append({"time": manifest["generated_at"], "action": "export", "detail": "Exported graph.json, directed Mermaid and full-evidence GraphML from final graph."})
    write_json(result_path, result)
    print(json.dumps({"status": "exported", "nodes": len(graph.get("nodes", [])), "edges": len(graph.get("edges", [])), "graph_sha256": graph_sha256(graph), "manifest": str(manifest_path)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
