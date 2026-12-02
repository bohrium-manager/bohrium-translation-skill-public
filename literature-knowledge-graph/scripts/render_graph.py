#!/usr/bin/env python3
"""Render real PNG/PDF/SVG previews from the final graph using Matplotlib.

If rendering fails, the script reports an unavailable preview and never creates
placeholder images. Matplotlib is optional; all other pipeline scripts use only
the Python standard library.
"""
import argparse
import datetime as dt
import hashlib
import json
import math
import shlex
import sys
from pathlib import Path

from kg_tool import graph_sha256, read_json, write_json

COLORS = {
    "researcher": "#7C3AED", "material": "#0891B2", "method": "#2563EB",
    "task": "#059669", "metric": "#D97706", "conclusion": "#DC2626",
}


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def choose_font():
    from matplotlib import font_manager
    installed = {f.name for f in font_manager.fontManager.ttflist}
    for name in ("Noto Sans CJK SC", "Source Han Sans SC", "WenQuanYi Zen Hei", "SimHei", "Microsoft YaHei", "Arial Unicode MS", "DejaVu Sans"):
        if name in installed:
            return name
    return "DejaVu Sans"


def update_result(path, preview):
    result = read_json(path)
    result.setdefault("artifacts", {})["preview"] = preview
    result.setdefault("change_log", []).append({
        "time": dt.datetime.now(dt.timezone.utc).isoformat(),
        "action": "render",
        "detail": "Rendered PNG/PDF/SVG from final graph." if preview["status"] == "rendered" else "Preview unavailable: " + preview.get("reason", "unknown"),
    })
    write_json(path, result)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--result", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    result_path = Path(args.result)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    manifest_path = out / "preview-manifest.json"
    command = f"python3 {shlex.quote(str(Path(__file__).resolve()))} --result {shlex.quote(str(result_path))} --out {shlex.quote(str(out))}"
    try:
        result = read_json(result_path)
        graph = result["graph"]
        graph_hash = graph_sha256(graph)
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.patches import FancyArrowPatch
        font = choose_font()
        plt.rcParams["font.family"] = font
        plt.rcParams["axes.unicode_minus"] = False

        nodes = graph.get("nodes", [])
        edges = graph.get("edges", [])
        if not nodes:
            raise ValueError("cannot render an empty graph")
        count = len(nodes)
        radius = max(4.0, count * 0.38)
        positions = {}
        for i, node in enumerate(nodes):
            angle = 2 * math.pi * i / count - math.pi / 2
            positions[node["id"]] = (radius * math.cos(angle), radius * math.sin(angle))
        side = min(34.0, max(12.0, 10.0 + count * 0.22))
        fig, ax = plt.subplots(figsize=(side, side * 0.78))
        ax.set_aspect("equal")
        ax.axis("off")

        for edge in edges:
            start, end = positions[edge["source"]], positions[edge["target"]]
            patch = FancyArrowPatch(start, end, arrowstyle="-|>", mutation_scale=13,
                                    linewidth=1.25, color="#DC2626" if edge.get("negated") else "#64748B",
                                    connectionstyle="arc3,rad=0.08", alpha=0.82, zorder=1,
                                    shrinkA=42, shrinkB=42)
            ax.add_patch(patch)
            mx, my = (start[0] + end[0]) / 2, (start[1] + end[1]) / 2
            label = edge.get("type", "") + (" [negated]" if edge.get("negated") else "")
            ax.text(mx, my, label, fontsize=max(5, 8 - count / 40), color="#475569",
                    ha="center", va="center", bbox={"facecolor": "white", "edgecolor": "none", "alpha": 0.72, "pad": 0.6}, zorder=2)

        for node in nodes:
            x, y = positions[node["id"]]
            color = COLORS.get(node.get("type"), "#64748B")
            name = node.get("name") or node["id"]
            if len(name) > 42:
                name = name[:39] + "..."
            label = f"{name}\n{node['id']}"
            ax.text(x, y, label, fontsize=max(5.5, 8.0 - count / 60), color="white",
                    ha="center", va="center", zorder=4, wrap=True,
                    bbox={"boxstyle": "round,pad=0.48", "facecolor": color, "edgecolor": "white", "linewidth": 1.4})

        ax.set_xlim(-radius * 1.35, radius * 1.35)
        ax.set_ylim(-radius * 1.2, radius * 1.2)
        ax.set_title(f"Literature knowledge graph — {count} nodes / {len(edges)} edges\ngraph sha256 {graph_hash[:16]}", fontsize=13, pad=16)
        fig.text(0.01, 0.01, "Real rendering from the final result graph. Full evidence: graph.graphml / result.json", fontsize=8, color="#64748B")
        fig.tight_layout(rect=(0, 0.025, 1, 1))
        paths = {"png": out / "graph.png", "pdf": out / "graph.pdf", "svg": out / "graph.svg"}
        fig.savefig(paths["png"], dpi=180, bbox_inches="tight", facecolor="white")
        fig.savefig(paths["pdf"], bbox_inches="tight", facecolor="white")
        fig.savefig(paths["svg"], bbox_inches="tight", facecolor="white")
        plt.close(fig)
        for path in paths.values():
            if not path.is_file() or path.stat().st_size == 0:
                raise RuntimeError(f"renderer did not produce {path}")
        if not paths["png"].read_bytes().startswith(b"\x89PNG\r\n\x1a\n"):
            raise RuntimeError("PNG signature check failed")
        if not paths["pdf"].read_bytes().startswith(b"%PDF"):
            raise RuntimeError("PDF signature check failed")

        manifest = {
            "schema_version": "literature-kg/preview-v2",
            "status": "rendered",
            "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
            "graph_sha256": graph_hash,
            "renderer": "matplotlib",
            "renderer_version": matplotlib.__version__,
            "backend": "Agg",
            "font": font,
            "command": command,
            "files": {kind: {"path": str(path), "bytes": path.stat().st_size, "sha256": sha256_file(path)} for kind, path in paths.items()},
        }
        write_json(manifest_path, manifest)
        preview = {"status": "rendered", "png": str(paths["png"]), "pdf": str(paths["pdf"]), "svg": str(paths["svg"]), "manifest": str(manifest_path), "graph_sha256": graph_hash}
        update_result(result_path, preview)
        print(json.dumps(manifest, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        result = read_json(result_path)
        graph_hash = graph_sha256(result.get("graph", {"nodes": [], "edges": []}))
        manifest = {"schema_version": "literature-kg/preview-v2", "status": "unavailable", "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(), "graph_sha256": graph_hash, "command": command, "reason": str(exc)}
        write_json(manifest_path, manifest)
        update_result(result_path, {"status": "unavailable", "manifest": str(manifest_path), "reason": str(exc), "graph_sha256": graph_hash})
        print(f"PREVIEW UNAVAILABLE: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
