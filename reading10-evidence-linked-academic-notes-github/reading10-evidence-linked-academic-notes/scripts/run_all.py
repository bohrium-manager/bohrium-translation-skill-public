#!/usr/bin/env python3
"""Harbor entry point: start an honest partial, then verify and finalize.

  python3 run_all.py start --case /input/case.json --work /app/work --out /app/output
  python3 run_all.py finalize --case /input/case.json --work /app/work --out /app/output
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

from compile_notes import artifact_manifest, compile_outputs
from verify_notes import (contract_field_specs, expand_evidence_refs, load_json,
                          project_contract, section_ranges, statement_text,
                          validate_notes, write_json)

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
MATERIAL_KEYS = ("pdf", "paper", "document", "source", "material", "file", "path", "input")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""): h.update(chunk)
    return h.hexdigest()


def _walk_values(value, key=""):
    if isinstance(value, dict):
        for k, v in value.items():
            yield from _walk_values(v, str(k).lower())
    elif isinstance(value, list):
        for v in value: yield from _walk_values(v, key)
    elif isinstance(value, str):
        yield key, value


def discover_pdf(case, input_root="/input", explicit=None, case_path=None):
    if explicit:
        if not os.path.isfile(explicit): raise FileNotFoundError("Explicit PDF not found: %s" % explicit)
        return os.path.abspath(explicit), [], "explicit"
    case_dir = os.path.dirname(os.path.abspath(case_path)) if case_path else None
    declared = []
    for key, value in _walk_values(case):
        if not value.lower().endswith(".pdf"): continue
        trials = [value] if os.path.isabs(value) else []
        if not os.path.isabs(value):
            if case_dir: trials.append(os.path.join(case_dir, value))
            trials.append(os.path.join(input_root, value))
        resolved = next((os.path.abspath(p) for p in trials if os.path.isfile(p)), None)
        priority = MATERIAL_KEYS.index(key) if key in MATERIAL_KEYS else len(MATERIAL_KEYS)
        declared.append((priority, value, resolved))
    missing = [value for _priority, value, resolved in declared if not resolved]
    if missing:
        raise FileNotFoundError("Declared PDF path(s) do not exist: %s" % ", ".join(sorted(set(missing))))
    all_pdfs = []
    if os.path.isdir(input_root):
        for root, dirs, files in os.walk(input_root):
            dirs.sort()
            for name in sorted(files):
                if name.lower().endswith(".pdf"):
                    p = os.path.join(root, name)
                    if not os.path.islink(p): all_pdfs.append(os.path.abspath(p))
    candidates = [(priority, resolved) for priority, _value, resolved in declared if resolved]
    if candidates:
        candidates.sort()
        chosen = candidates[0][1]
        return chosen, [p for p in all_pdfs if p != chosen], "case.json"
    if len(all_pdfs) == 1: return all_pdfs[0], [], "input-directory"
    if all_pdfs:
        task_path = os.path.join(input_root, "task.md")
        task = open(task_path, encoding="utf-8").read() if os.path.isfile(task_path) else ""
        named = [p for p in all_pdfs if os.path.basename(p) in task]
        if len(named) == 1: return named[0], [p for p in all_pdfs if p != named[0]], "task.md filename"
        chosen = max(all_pdfs, key=lambda p: os.path.getsize(p))
        return chosen, [p for p in all_pdfs if p != chosen], "largest-pdf fallback; other PDFs disclosed and not merged"
    return None, [], "not_found"


def initial_result(case, source=None, reason="等待笔记提取", warnings=None):
    fields = {name: {"status": "pending", "reason": reason} for name in contract_field_specs(case)}
    return {
        "case_id": (case or {}).get("case_id") or (case or {}).get("id"),
        "status": "partial" if source else "unable", "output_contract": fields,
        "sources": source or {}, "run_status": {"state": "partial" if source else "unable", "reason": reason},
        "uncertainty": warnings or [], "change_records": [{"action": "start", "description": reason}],
    }


def notes_template(case, parsed):
    card = {}
    for key in ("research_question", "data_materials", "methods", "main_findings",
                "conclusions", "limitations"):
        card[key] = {"status": "reported", "text": "", "conditions": "", "evidence": []}
    sections = []
    for sec in section_ranges(parsed):
        sections.append({
            "section_id": sec["section_id"], "number": sec["number"], "title": sec["title"],
            "status": "reported", "purpose": "", "method": "", "results": "", "conclusion": "", "link": "",
            "evidence": [], "key_points": [],
        })
    st = parsed.get("structure", {})
    return {
        "schema": "evidence-linked-notes/2.0",
        "case_id": case.get("case_id") or case.get("id"),
        "source_sha256": (parsed.get("source") or {}).get("sha256"),
        "doc": {"title": (st.get("title") or {}).get("text") or "", "paper_type": "other",
                "language": "", "notes_language": "zh", "one_sentence": ""},
        "paper_card": card, "section_notes": sections, "knowledge_points": [],
        "evidence_registry": {}, "contract_answers": {}, "unreported": [], "uncertainty": list(parsed.get("warnings") or []),
        "change_records": [],
    }


def render_outline(parsed):
    lines = ["# 原文结构（阅读顺序）", "", "源文件 SHA-256：`%s`" % (parsed.get("source") or {}).get("sha256"), ""]
    for sec in section_ranges(parsed):
        lines.append("- `%s` %s %s（PDF 第 %s–%s 页，%d 块）" % (
            sec["section_id"], sec["number"], sec["title"], sec["page_start"], sec["page_end"], len(sec["block_ids"])))
    return "\n".join(lines) + "\n"


def invalidate_generated_outputs(out_dir):
    """Prevent a timed-out/failed run from leaving a previous paper's success."""
    names = ("result.json", "notes.md", "notes.json", "paper_card.json", "knowledge_points.jsonl",
             "search_index.jsonl", "evidence.json", "slide_evidence.json", "verification.json",
             "review_checklist.md", "artifact_manifest.json", "deck.pptx")
    for name in names:
        path = os.path.join(out_dir, name)
        if os.path.isfile(path): os.remove(path)
    preview_dir = os.path.join(out_dir, "previews")
    if os.path.isdir(preview_dir):
        for name in os.listdir(preview_dir):
            if name == "deck.pdf" or name == "preview_manifest.json" or (name.startswith("slide") and name.endswith(".png")):
                path = os.path.join(preview_dir, name)
                if os.path.isfile(path): os.remove(path)


def start(args):
    os.makedirs(args.work, exist_ok=True); os.makedirs(args.out, exist_ok=True)
    case = load_json(args.case)
    if not case.get("case_id") and not case.get("id"):
        raise ValueError("case.json must contain case_id")
    write_json(os.path.join(args.out, "result.json"), initial_result(case, reason="正在解析当前 PDF"))
    pdf, other, method = discover_pdf(case, args.input, args.pdf, args.case)
    if not pdf:
        result = initial_result(case, reason="未找到可读取的 PDF；请提供实际材料路径", warnings=["材料缺失"])
        write_json(os.path.join(args.out, "result.json"), result)
        print("unable: no PDF found"); return 0
    digest = sha256(pdf)
    parsed_path = os.path.join(args.work, "parsed.json")
    if os.path.isfile(parsed_path):
        try:
            old_source = (load_json(parsed_path).get("source") or {}).get("sha256")
            if old_source and old_source != digest: invalidate_generated_outputs(args.out)
        except Exception:
            pass
    cmd = [sys.executable, os.path.join(SCRIPT_DIR, "parse_pdf.py"), "--pdf", pdf, "--out", parsed_path]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
    if proc.returncode or not os.path.isfile(parsed_path):
        result = initial_result(case, source={"pdf": pdf, "sha256": digest},
                                reason="PDF 解析失败：" + (proc.stderr or proc.stdout)[-500:])
        result["status"] = "unable"; result["run_status"]["state"] = "unable"
        write_json(os.path.join(args.out, "result.json"), result)
        print("unable: parser failed"); return 0
    parsed = load_json(parsed_path)
    parsed.setdefault("source", {})["sha256"] = digest
    parsed["source"]["pdf"] = os.path.abspath(pdf)
    parsed["source"]["other_materials"] = other
    parsed["source"]["selection_method"] = method
    if other:
        parsed.setdefault("warnings", []).append("检测到其他 PDF 未合并进主笔记；请确认是否为补充材料")
    if not (parsed.get("structure", {}).get("sections")):
        parsed.setdefault("warnings", []).append("未识别章节标题，已降级为按 PDF 物理页组织笔记")
    write_json(parsed_path, parsed)
    template = notes_template(case, parsed)
    write_json(os.path.join(args.work, "notes.template.json"), template)
    notes_path = os.path.join(args.work, "notes.json")
    if os.path.isfile(notes_path):
        try:
            old = load_json(notes_path)
            if old.get("source_sha256") != digest:
                write_json(notes_path, template)
        except Exception:
            write_json(notes_path, template)
    else:
        write_json(notes_path, template)
    with open(os.path.join(args.work, "outline.md") + ".tmp", "w", encoding="utf-8") as f: f.write(render_outline(parsed))
    os.replace(os.path.join(args.work, "outline.md") + ".tmp", os.path.join(args.work, "outline.md"))
    write_json(os.path.join(args.out, "result.json"), initial_result(
        case, parsed["source"], warnings=parsed.get("warnings") or []))
    print(json.dumps({"ok": True, "pdf": pdf, "sha256": digest,
                      "pages": parsed["source"].get("page_count"),
                      "sections": len(template["section_notes"]),
                      "notes": notes_path}, ensure_ascii=False))
    return 0


def _run(cmd, timeout=180):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def finalize(args):
    os.makedirs(args.out, exist_ok=True)
    case = load_json(args.case)
    if not case.get("case_id") and not case.get("id"):
        raise ValueError("case.json must contain case_id")
    write_json(os.path.join(args.out, "result.json"), initial_result(case, reason="正在执行新鲜校验与最终编译"))
    parsed_path = os.path.join(args.work, "parsed.json")
    notes_path = os.path.join(args.work, "notes.json")
    if not os.path.isfile(parsed_path) or not os.path.isfile(notes_path):
        write_json(os.path.join(args.out, "result.json"), initial_result(
            case, reason="缺少 parsed.json 或 notes.json；请先执行 start 并完成逐节阅读"))
        return 0 if args.allow_partial else 2
    parsed, notes = load_json(parsed_path), expand_evidence_refs(load_json(notes_path))
    write_json(notes_path, notes)
    source = parsed.get("source") or {}
    pdf = source.get("pdf")
    if not pdf or not os.path.isfile(pdf):
        raise FileNotFoundError("Current source PDF is missing: %s" % pdf)
    actual_digest = sha256(pdf)
    if (not re.fullmatch(r"[0-9a-fA-F]{64}", str(source.get("sha256") or "")) or
            source.get("sha256") != actual_digest or notes.get("source_sha256") != actual_digest):
        invalidate_generated_outputs(args.out)
        write_json(os.path.join(args.out, "result.json"), initial_result(
            case, source=source, reason="当前 PDF 哈希与 parsed/notes 不一致；禁止复用旧笔记，请重新 start"))
        return 0 if args.allow_partial else 2
    artifacts = {"notes": "notes.md", "paper_card": "paper_card.json",
                 "knowledge_points": "knowledge_points.jsonl", "search_index": "search_index.jsonl"}
    # Core scientific deliverables are compiled before any optional rendering.
    report, values = validate_notes(notes, parsed, case, artifacts)
    compile_outputs(notes, parsed, case, report, values, args.out, artifacts)
    artifact_manifest(args.out)

    if not args.no_ppt:
        try:
            proc = _run([sys.executable, os.path.join(SCRIPT_DIR, "build_ppt.py"),
                         "--parsed", parsed_path, "--notes", notes_path,
                         "--out-dir", args.out, "--deck", "deck.pptx"], timeout=120)
            if proc.returncode == 0 and os.path.isfile(os.path.join(args.out, "deck.pptx")):
                artifacts["deck"] = "deck.pptx"
                slide_evidence = os.path.join(args.out, "evidence.json")
                if os.path.isfile(slide_evidence):
                    os.replace(slide_evidence, os.path.join(args.out, "slide_evidence.json"))
                    artifacts["slide_evidence"] = "slide_evidence.json"
            else:
                artifacts["deck"] = {"status": "failed", "reason": (proc.stderr or proc.stdout)[-400:]}
        except Exception as exc:
            artifacts["deck"] = {"status": "failed", "reason": str(exc)[:400]}
    if not args.no_render and isinstance(artifacts.get("deck"), str):
        try:
            proc = _run([sys.executable, os.path.join(SCRIPT_DIR, "render_preview.py"),
                         "--deck", os.path.join(args.out, "deck.pptx"),
                         "--out-dir", os.path.join(args.out, "previews")], timeout=150)
            manifest = os.path.join(args.out, "previews", "preview_manifest.json")
            pdf_path = os.path.join(args.out, "previews", "deck.pdf")
            valid = proc.returncode == 0 and os.path.isfile(manifest) and os.path.isfile(pdf_path)
            pm = load_json(manifest) if valid else {}
            pngs = pm.get("pngs") or []
            pngs = [os.path.abspath(x) if os.path.isabs(x) else os.path.join(args.out, "previews", x) for x in pngs]
            preview_root = os.path.realpath(os.path.join(args.out, "previews"))
            valid = valid and bool(pngs) and pm.get("count") == len(pngs)
            valid = valid and all(os.path.isfile(x) and os.path.realpath(x).startswith(preview_root + os.sep) for x in pngs)
            with zipfile.ZipFile(os.path.join(args.out, "deck.pptx")) as zf:
                slide_count = len([n for n in zf.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)])
            valid = valid and slide_count == len(pngs)
            if valid:
                artifacts["previews"] = [os.path.relpath(x, args.out) for x in pngs]
                artifacts["preview_pdf"] = "previews/deck.pdf"
            else:
                artifacts["previews"] = {"status": "unavailable", "reason": (proc.stderr or proc.stdout)[-400:] or "preview page-count validation failed"}
        except Exception as exc:
            artifacts["previews"] = {"status": "unavailable", "reason": str(exc)[:400]}
    report, values = validate_notes(notes, parsed, case, artifacts)
    if isinstance(artifacts.get("deck"), dict):
        report["warnings"].append({"code": "PPT", "path": "artifacts.deck", "message": "可编辑 PPT 生成失败；核心笔记已保留"})
    if isinstance(artifacts.get("previews"), dict):
        report["warnings"].append({"code": "PREVIEW", "path": "artifacts.previews", "message": "PPT 预览未渲染；核心笔记已保留"})
    result = compile_outputs(notes, parsed, case, report, values, args.out, artifacts)
    artifact_manifest(args.out)
    print("status=%s verification=%s sections=%s/%s quotes=%s/%s errors=%d warnings=%d" % (
        result["status"], report["status"], report["metrics"]["covered_sections"],
        report["metrics"]["required_sections"], report["metrics"]["quotes_exact"], report["metrics"]["quotes"],
        len(report["errors"]), len(report["warnings"])))
    return 0 if args.allow_partial or result["status"] == "success" else 2


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="command", required=True)
    for name in ("start", "finalize"):
        p = sub.add_parser(name)
        p.add_argument("--case", default="/input/case.json")
        p.add_argument("--work", default="/app/work"); p.add_argument("--out", default="/app/output")
        p.add_argument("--input", default="/input")
        p.add_argument("--allow-partial", action="store_true")
        if name == "start": p.add_argument("--pdf")
        else:
            p.add_argument("--no-ppt", action="store_true"); p.add_argument("--no-render", action="store_true")
    args = ap.parse_args(argv)
    try:
        return start(args) if args.command == "start" else finalize(args)
    except Exception as exc:
        os.makedirs(args.out, exist_ok=True)
        case, parsed = {}, None
        try: case = load_json(args.case)
        except Exception: pass
        # Recover all valid current-note content instead of deleting it. A run
        # exception can only produce partial, never a stale success.
        try:
            parsed = load_json(os.path.join(args.work, "parsed.json"))
            notes = expand_evidence_refs(load_json(os.path.join(args.work, "notes.json")))
            source = parsed.get("source") or {}
            if not source.get("pdf") or sha256(source["pdf"]) != source.get("sha256") or notes.get("source_sha256") != source.get("sha256"):
                raise ValueError("source binding mismatch")
            report, _values = validate_notes(notes, parsed, case)
            report["errors"].append({"code": "RUN_EXCEPTION", "path": args.command, "message": str(exc)[:1000]})
            report["status"] = "fail"; report["derived_run_status"] = "partial"
            artifacts = {"notes": "notes.md", "paper_card": "paper_card.json",
                         "knowledge_points": "knowledge_points.jsonl", "search_index": "search_index.jsonl"}
            if os.path.isfile(os.path.join(args.out, "deck.pptx")): artifacts["deck"] = "deck.pptx"
            values, _missing = project_contract(notes, parsed, report.get("anchors") or [], report, artifacts, "partial")
            result = compile_outputs(notes, parsed, case, report, values, args.out, artifacts)
            result["run_status"] = {"state": "partial", "reason": "运行异常，已保留当前笔记：" + str(exc)[:800]}
            write_json(os.path.join(args.out, "result.json"), result)
            artifact_manifest(args.out)
        except Exception:
            source = (parsed or {}).get("source") if parsed else None
            result = initial_result(case, source=source, reason="运行异常，尚未形成可恢复笔记：" + str(exc)[:800])
            write_json(os.path.join(args.out, "result.json"), result)
        print("ERROR: %s" % exc, file=sys.stderr)
        return 0 if args.allow_partial else 2


if __name__ == "__main__":
    raise SystemExit(main())
