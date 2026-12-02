#!/usr/bin/env python3
"""Merge a small agent-written patch into notes.json without rewriting the whole paper."""
import argparse
import copy
import json
from verify_notes import load_json, write_json


def merge_dict(base, patch):
    out = copy.deepcopy(base)
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = merge_dict(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def merge_by_id(base, patch, key):
    out = copy.deepcopy(base or [])
    positions = {str(x.get(key)): i for i, x in enumerate(out) if isinstance(x, dict) and x.get(key)}
    for item in patch or []:
        if not isinstance(item, dict) or not item.get(key):
            raise ValueError("list patch item requires " + key)
        identity = str(item[key])
        if identity in positions:
            i = positions[identity]; out[i] = merge_dict(out[i], item)
        else:
            positions[identity] = len(out); out.append(copy.deepcopy(item))
    return out


def apply_patch(notes, patch, label="agent patch"):
    if not isinstance(patch, dict): raise ValueError("patch must be a JSON object")
    for key in ("case_id", "source_sha256"):
        if key in patch and patch[key] != notes.get(key): raise ValueError(key + " cannot be changed by a patch")
    out = copy.deepcopy(notes)
    for key in ("doc", "paper_card", "contract_answers", "evidence_registry"):
        if key in patch: out[key] = merge_dict(out.get(key) or {}, patch[key])
    if "section_notes" in patch:
        out["section_notes"] = merge_by_id(out.get("section_notes"), patch["section_notes"], "section_id")
    if "knowledge_points" in patch:
        out["knowledge_points"] = merge_by_id(out.get("knowledge_points"), patch["knowledge_points"], "id")
    for key in ("unreported", "uncertainty"):
        if key in patch:
            existing = out.get(key) or []
            seen = {json.dumps(x, ensure_ascii=False, sort_keys=True) for x in existing}
            for item in patch[key]:
                marker = json.dumps(item, ensure_ascii=False, sort_keys=True)
                if marker not in seen: existing.append(item); seen.add(marker)
            out[key] = existing
    out.setdefault("change_records", []).append({"action": "patch", "description": label})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--notes", required=True); ap.add_argument("--patch", required=True)
    ap.add_argument("--label", default="agent patch")
    args = ap.parse_args(argv)
    notes, patch = load_json(args.notes), load_json(args.patch)
    out = apply_patch(notes, patch, args.label)
    write_json(args.notes, out)
    print(json.dumps({"ok": True, "sections": len(out.get("section_notes") or []),
                      "knowledge_points": len(out.get("knowledge_points") or []),
                      "registered_evidence": len(out.get("evidence_registry") or {})}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
