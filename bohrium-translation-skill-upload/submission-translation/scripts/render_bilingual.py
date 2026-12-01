#!/usr/bin/env python3
"""Render bilingual Markdown from result.json plus the trusted segmented source.

The segmented source, not a manually copied second version, supplies source text.
This prevents JSON and Markdown from silently diverging.
"""
from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

from verify_translation import ID_KEYS, TARGET_KEYS, field, find_paragraphs, find_terms, load_json, norm_text


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        handle.write(text)
        temp = Path(handle.name)
    temp.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--result", default=Path("/app/output/result.json"), type=Path)
    parser.add_argument("--segmented", default=Path("/app/work/segmented_doc.json"), type=Path)
    parser.add_argument("--out", default=Path("/app/output/bilingual.md"), type=Path)
    args = parser.parse_args()
    data = load_json(args.result)
    segmented = load_json(args.segmented)
    if not isinstance(data, dict) or not isinstance(segmented, dict):
        raise SystemExit("result and segmented source must be JSON objects")
    actual = find_paragraphs(data)
    by_id = {str(field(p, ID_KEYS)): p for p in actual if isinstance(p, dict)}
    terms = find_terms(data)
    lines = ["# 科研文献双语对照译文", "",
             f"- case_id：`{data.get('case_id', '')}`",
             f"- 状态：`{data.get('status', '')}`",
             "- 段号、页码与原文均来自分段源文件；译文来自 result.json。", ""]
    if terms:
        lines.extend(["## 锁定术语表", "", "| 源术语 | 锁定译名 | 备注 |", "|---|---|---|"])
        for item in terms:
            source = field(item, ("source_term", "term_en", "source", "term", "english"))
            target = field(item, ("translation", "term_zh", "target", "zh", "chinese"))
            note = item.get("note", "") if isinstance(item, dict) else ""
            lines.append(f"| {source or ''} | {target or ''} | {note} |")
        lines.append("")
    lines.extend(["## 段落对照", ""])
    current_section = None
    for source_para in segmented.get("paragraphs", []):
        para_id = str(source_para.get("para_id"))
        section = source_para.get("section") or "未分节"
        if section != current_section:
            lines.extend([f"### {section}", ""])
            current_section = section
        target_para = by_id.get(para_id, {})
        translation = norm_text(field(target_para, TARGET_KEYS)) if target_para else ""
        lines.extend([
            f"#### 【{para_id}】页 {source_para.get('page', '未知')}｜{source_para.get('type', 'body')}",
            "",
            "**原文**",
            "",
            str(source_para.get("source_text", "")),
            "",
            "**译文**",
            "",
            translation or "[未翻译]",
            "",
        ])
        note = target_para.get("notes", target_para.get("note", "")) if target_para else ""
        if note:
            lines.extend([f"译注：{note}", ""])
    atomic_write(args.out, "\n".join(lines))
    print(json.dumps({"out": str(args.out), "source_paragraphs": len(segmented.get("paragraphs", [])),
                      "translated_paragraphs": len(by_id)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
