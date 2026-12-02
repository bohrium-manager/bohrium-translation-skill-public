#!/usr/bin/env python3
"""Compile verified notes into reusable JSON/Markdown/JSONL and result.json."""
from __future__ import annotations

import csv
import hashlib
import json
import os
from verify_notes import (REQUIRED_CARD, evidence_list, load_json, section_ranges,
                          source_blocks, statement_text, write_json)


def atomic_text(path, text):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = os.path.abspath(path) + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(tmp, path)


def anchor_label(ev, blocks):
    bid = ev.get("block") or ev.get("block_id") or "?"
    b = blocks.get(bid) or {}
    return "p.%s · %s" % (b.get("page") or ev.get("page") or "?", bid)


def render_evidence(evidence, blocks, seen=None):
    lines = []
    for ev in evidence:
        label = anchor_label(ev, blocks)
        key = (ev.get("block") or ev.get("block_id"), str(ev.get("quote") or "").strip())
        lines.append("> 证据：%s" % label)
        if seen is not None and key in seen:
            lines[-1] += "（同一引文见首次出现）"
        elif ev.get("quote"):
            lines.append("> “%s”" % str(ev["quote"]).strip())
        if seen is not None: seen.add(key)
    return lines


def render_markdown(notes, parsed, report):
    blocks = source_blocks(parsed); seen_evidence = set()
    doc = notes.get("doc") or {}
    title = doc.get("title") or (parsed.get("structure", {}).get("title") or {}).get("text") or "未识别标题"
    out = ["# %s" % title, "", "> 结构化精读笔记；锚点使用 PDF 物理页码与解析块号。", ""]
    out += ["- `case_id`：%s" % (notes.get("case_id") or "unknown"),
            "- `source_sha256`：`%s`" % (notes.get("source_sha256") or "unknown"),
            "- 论文类型：%s；笔记语言：%s" % (doc.get("paper_type") or "other", doc.get("notes_language") or "zh"), ""]
    if doc.get("one_sentence"):
        out += ["## 0. 速览", "", doc["one_sentence"], ""]
    out += ["## 1. 论文卡片", ""]
    labels = {
        "research_question": "研究问题", "data_materials": "数据与材料", "methods": "方法与条件",
        "main_findings": "主要发现", "conclusions": "结论", "limitations": "局限",
        "novelty": "创新点", "preconditions": "前提条件", "contributions": "贡献", "reported_metrics": "报告指标",
    }
    card = notes.get("paper_card") or {}
    for key, label in labels.items():
        value = card.get(key)
        if value is None: continue
        values = value if isinstance(value, list) else [value]
        out += ["### 1.%s %s" % (key, label), ""]
        for item in values:
            status = item.get("status", "reported") if isinstance(item, dict) else "reported"
            if status == "not_reported":
                out += ["**未报告。** %s" % (item.get("reason") or "原文未报告"), ""]
                continue
            out += [statement_text(item), ""]
            if isinstance(item, dict) and item.get("conditions"):
                out += ["**成立条件：** %s" % item["conditions"], ""]
            if isinstance(item, dict): out += render_evidence(evidence_list(item), blocks, seen_evidence) + [""]
    out += ["## 2. 按原文章节组织的笔记", ""]
    for sec in notes.get("section_notes") or []:
        heading = " ".join(str(x) for x in (sec.get("number"), sec.get("title")) if x)
        out += ["### %s" % heading, "", "`section_id=%s`" % (sec.get("section_id") or "?"), ""]
        if sec.get("status") in ("omitted", "not_reported"):
            out += ["**未总结。** %s" % (sec.get("omission_reason") or sec.get("reason") or ""), ""]
            continue
        for key, label in (("purpose", "目的"), ("method", "方法"), ("methods", "方法"),
                           ("results", "结果"), ("conclusion", "结论"), ("link", "章节承接")):
            if sec.get(key): out += ["**%s：** %s" % (label, sec[key]), ""]
        out += render_evidence(evidence_list(sec), blocks, seen_evidence) + [""]
        if sec.get("key_points"):
            out += ["**要点：**", ""]
            for point in sec["key_points"]:
                out += ["- %s" % statement_text(point)]
                if isinstance(point, dict):
                    ids = ", ".join(anchor_label(e, blocks) for e in evidence_list(point))
                    if ids: out += ["  - 锚点：%s" % ids]
            out += [""]
    out += ["## 3. 可检索知识点", ""]
    for kp in notes.get("knowledge_points") or []:
        aliases = "；别名：" + "、".join(kp.get("aliases") or []) if kp.get("aliases") else ""
        out += ["### %s · %s" % (kp.get("id"), kp.get("term")),
                "", "- 类型：%s%s" % (kp.get("type"), aliases),
                "- 内容：%s" % statement_text(kp)]
        if kp.get("conditions"): out += ["- 条件：%s" % kp["conditions"]]
        if kp.get("related"): out += ["- 关联：%s" % ", ".join(kp["related"])]
        out += [""] + render_evidence(evidence_list(kp), blocks, seen_evidence) + [""]
    out += ["## 4. 未报告、不确定性与复核边界", ""]
    for item in notes.get("unreported") or []:
        out += ["- 未报告：%s" % (item.get("item") if isinstance(item, dict) else item)]
        if isinstance(item, dict) and item.get("reason"): out += ["  - 原因/检索范围：%s" % item["reason"]]
    for item in notes.get("uncertainty") or []:
        if isinstance(item, dict):
            kind = item.get("type") or item.get("kind") or "general"
            text = statement_text(item) or item.get("reason") or item.get("message") or "需人工复核"
            out += ["- 不确定性（%s）：%s" % (kind, text)]
            ids = ", ".join(anchor_label(e, blocks) for e in evidence_list(item))
            if ids: out += ["  - 锚点：%s；逐字引文见 evidence.json" % ids]
        else:
            out += ["- 不确定性：%s" % item]
    for warning in report.get("warnings") or []:
        out += ["- 校验警告：%s — %s" % (warning["path"], warning["message"])]
    out += ["", "### 机器检查与人工复核的分工", ""]
    out += ["- 机器检查：章节覆盖、块号存在性、引文逐字匹配、数值与单位、知识点去重、契约字段覆盖。"]
    out += ["- 人工复核：释义是否被原文语义蕴含、比较方向与因果强度、图像像素、OCR 与公式排版。", ""]
    return "\n".join(out)


def render_review(report):
    out = ["# 复核清单", "", "机器状态：**%s**；运行状态：**%s**。" % (report.get("status"), report.get("derived_run_status")), ""]
    out += ["## 必须先修复的错误", ""]
    if report.get("errors"):
        for e in report["errors"]: out += ["- `%s` `%s`：%s" % (e["code"], e["path"], e["message"])]
    else: out += ["- 无。"]
    out += ["", "## 警告", ""]
    if report.get("warnings"):
        for e in report["warnings"]: out += ["- `%s` `%s`：%s" % (e["code"], e["path"], e["message"])]
    else: out += ["- 无。"]
    out += ["", "## 人工复核", ""]
    out += ["- " + x for x in report.get("human_review") or []]
    return "\n".join(out) + "\n"


def search_entries(notes, report=None):
    entries = []
    report = report or {}
    run_status = report.get("derived_run_status") or "unknown"
    verification_status = report.get("status") or "unknown"
    errors = report.get("errors") or []
    global_error = any(e.get("path") in ("case", "schema", "source.sha256", "source_sha256", "sources.unread_pages")
                       for e in errors)

    def path_failed(path):
        return global_error or any(e.get("path") == path or str(e.get("path", "")).startswith(path + ".") or
                                   str(e.get("path", "")).startswith(path + "[") for e in errors)

    card = notes.get("paper_card") or {}
    for key, value in card.items():
        values = value if isinstance(value, list) else [value]
        for i, item in enumerate(values):
            if not isinstance(item, dict): continue
            path = "paper_card.%s%s" % (key, ("[%d]" % i) if isinstance(value, list) else "")
            entries.append({"id": "CARD.%s.%d" % (key, i), "kind": key, "term": key, "source_path": path,
                            "text": statement_text(item), "conditions": item.get("conditions") or "",
                            "aliases": [], "evidence": evidence_list(item), "status": item.get("status", "reported")})
    for i, sec in enumerate(notes.get("section_notes") or []):
        sid = sec.get("section_id") or str(i); sec_path = "section_notes[%d]" % i
        for key in ("purpose", "method", "methods", "results", "conclusion", "link"):
            if sec.get(key):
                entries.append({"id": "SECTION.%s.%s" % (sid, key), "kind": "section_" + key, "source_path": sec_path,
                                "term": sec.get("title") or sid, "text": sec[key], "conditions": "",
                                "aliases": [], "evidence": evidence_list(sec), "status": sec.get("status", "reported")})
        for j, point in enumerate(sec.get("key_points") or []):
            entries.append({"id": "SECTION.%s.point.%d" % (sid, j), "kind": "section_point",
                            "source_path": "%s.key_points[%d]" % (sec_path, j),
                            "term": sec.get("title") or sid, "text": statement_text(point), "conditions": "",
                            "aliases": [], "evidence": evidence_list(point) if isinstance(point, dict) else evidence_list(sec),
                            "status": "reported"})
    for i, kp in enumerate(notes.get("knowledge_points") or []):
        entries.append({"id": kp.get("id"), "kind": kp.get("type"), "term": kp.get("term"),
                        "source_path": "knowledge_points[%d]" % i,
                        "text": statement_text(kp), "conditions": kp.get("conditions") or "",
                        "aliases": kp.get("aliases") or [], "evidence": evidence_list(kp),
                        "status": kp.get("status", "reported")})
    for entry in entries:
        entry.update({"run_status": run_status, "verification_status": verification_status,
                      "usable": not path_failed(entry["source_path"])})
    return entries


def public_report(report):
    return {k: v for k, v in report.items() if not k.startswith("_")}


def compile_outputs(notes, parsed, case, report, contract_values, out_dir, artifacts=None):
    os.makedirs(out_dir, exist_ok=True)
    artifacts = artifacts or {}
    atomic_text(os.path.join(out_dir, "notes.md"), render_markdown(notes, parsed, report))
    atomic_text(os.path.join(out_dir, "review_checklist.md"), render_review(report))
    write_json(os.path.join(out_dir, "notes.json"), notes)
    write_json(os.path.join(out_dir, "paper_card.json"), {
        "schema": "evidence-linked-notes/paper-card/2.0", "case_id": notes.get("case_id"),
        "source_sha256": notes.get("source_sha256"), "doc": notes.get("doc") or {},
        "paper_card": notes.get("paper_card") or {}, "unreported": notes.get("unreported") or [],
    })
    write_json(os.path.join(out_dir, "evidence.json"), {
        "source_sha256": notes.get("source_sha256"), "anchors": report.get("anchors") or [],
    })
    write_json(os.path.join(out_dir, "verification.json"), public_report(report))
    with open(os.path.join(out_dir, "knowledge_points.jsonl") + ".tmp", "w", encoding="utf-8") as f:
        for kp in notes.get("knowledge_points") or []: f.write(json.dumps(kp, ensure_ascii=False, allow_nan=False) + "\n")
    os.replace(os.path.join(out_dir, "knowledge_points.jsonl") + ".tmp", os.path.join(out_dir, "knowledge_points.jsonl"))
    with open(os.path.join(out_dir, "search_index.jsonl") + ".tmp", "w", encoding="utf-8") as f:
        for entry in search_entries(notes, report): f.write(json.dumps(entry, ensure_ascii=False, allow_nan=False) + "\n")
    os.replace(os.path.join(out_dir, "search_index.jsonl") + ".tmp", os.path.join(out_dir, "search_index.jsonl"))

    status = report.get("derived_run_status") or "partial"
    sources = dict(parsed.get("source") or {})
    result = {
        "case_id": notes.get("case_id") or case.get("case_id") or case.get("id"),
        "status": status,
        "output_contract": contract_values,
        "paper_card": notes.get("paper_card") or {},
        "section_notes": notes.get("section_notes") or [],
        "knowledge_points": notes.get("knowledge_points") or [],
        "structured_notes": {"paper_card": notes.get("paper_card") or {},
                             "section_notes": notes.get("section_notes") or [],
                             "knowledge_points": notes.get("knowledge_points") or []},
        "sources": sources,
        "evidence_and_boundaries": {
            "anchors": report.get("anchors") or [], "unreported": notes.get("unreported") or [],
            "uncertain": notes.get("uncertainty") or [], "parser_warnings": parsed.get("warnings") or [],
        },
        "verification": public_report(report),
        "run_status": {"state": status, "reason": None if status == "success" else
                       "；".join(e["message"] for e in (report.get("errors") or [])[:5]) or "存在待人工复核项"},
        "uncertainty": notes.get("uncertainty") or [],
        "change_records": (notes.get("change_records") or []) + [
            {"action": "finalize", "description": "由当前源文件哈希下的新鲜校验结果确定最终状态"}],
        "human_review": report.get("human_review") or [],
        "artifacts": artifacts,
    }
    # Both nested and top-level projections make the original contract explicit.
    for key, value in contract_values.items():
        if key not in result: result[key] = value
    write_json(os.path.join(out_dir, "result.json"), result)
    return result


def artifact_manifest(out_dir):
    rows = []
    expected = {"result.json", "notes.md", "notes.json", "paper_card.json", "knowledge_points.jsonl",
                "search_index.jsonl", "evidence.json", "slide_evidence.json", "verification.json",
                "review_checklist.md", "deck.pptx"}
    names = [name for name in sorted(expected) if os.path.isfile(os.path.join(out_dir, name))]
    preview_dir = os.path.join(out_dir, "previews")
    preview_manifest = os.path.join(preview_dir, "preview_manifest.json")
    if os.path.isfile(preview_manifest):
        try:
            pm = load_json(preview_manifest)
            preview_names = {"preview_manifest.json"}
            if os.path.isfile(os.path.join(preview_dir, "deck.pdf")): preview_names.add("deck.pdf")
            for item in pm.get("pngs") or []:
                name = os.path.basename(str(item))
                if name == str(item) and os.path.isfile(os.path.join(preview_dir, name)): preview_names.add(name)
            names.extend(os.path.join("previews", name) for name in sorted(preview_names))
        except Exception:
            pass
    for rel in names:
        path = os.path.join(out_dir, rel)
        with open(path, "rb") as f: digest = hashlib.sha256(f.read()).hexdigest()
        rows.append({"path": rel, "bytes": os.path.getsize(path), "sha256": digest})
    value = {"artifacts": rows}
    write_json(os.path.join(out_dir, "artifact_manifest.json"), value)
    return value


def main(argv=None):
    import argparse
    from verify_notes import validate_notes
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--parsed", required=True); ap.add_argument("--notes", required=True)
    ap.add_argument("--case", default="/input/case.json"); ap.add_argument("--out", required=True)
    ap.add_argument("--allow-partial", action="store_true")
    args = ap.parse_args(argv)
    parsed, notes = load_json(args.parsed), load_json(args.notes)
    case = load_json(args.case)
    report, values = validate_notes(notes, parsed, case)
    result = compile_outputs(notes, parsed, case, report, values, args.out)
    artifact_manifest(args.out)
    print("wrote %s status=%s errors=%d" % (args.out, result["status"], len(report["errors"])))
    return 0 if args.allow_partial or result["status"] == "success" else 2


if __name__ == "__main__":
    raise SystemExit(main())
