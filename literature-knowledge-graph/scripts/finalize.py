#!/usr/bin/env python3
"""Run the deterministic finalization sequence and retain real execution logs."""
import argparse
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

from kg_tool import read_json, write_json


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--case", required=True)
    ap.add_argument("--paragraphs", required=True)
    ap.add_argument("--work", required=True, help="Reviewed graph.work.json")
    ap.add_argument("--queries", required=True, help="Query specifications, not handwritten answers")
    ap.add_argument("--out", required=True)
    ap.add_argument("--tmp", required=True, help="Writable directory for prequery graph and logs")
    ap.add_argument("--baseline")
    ap.add_argument("--candidates")
    ap.add_argument("--require-preview", action="store_true")
    args = ap.parse_args()
    script_dir = Path(__file__).resolve().parent
    out, tmp = Path(args.out), Path(args.tmp)
    out.mkdir(parents=True, exist_ok=True)
    tmp.mkdir(parents=True, exist_ok=True)
    result_path = out / "result.json"
    prequery = tmp / "result.prequery.json"
    executed = tmp / "queries.executed.json"
    records = []

    def run(name, command, allow_failure=False):
        started = dt.datetime.now(dt.timezone.utc).isoformat()
        proc = subprocess.run(command, text=True, capture_output=True)
        (tmp / f"{name}.stdout.log").write_text(proc.stdout, encoding="utf-8")
        (tmp / f"{name}.stderr.log").write_text(proc.stderr, encoding="utf-8")
        record = {"name": name, "command": command, "started_at": started, "finished_at": dt.datetime.now(dt.timezone.utc).isoformat(), "exit_code": proc.returncode, "stdout_log": str(tmp / f"{name}.stdout.log"), "stderr_log": str(tmp / f"{name}.stderr.log")}
        records.append(record)
        print(f"[{name}] exit={proc.returncode}")
        if proc.stdout:
            print(proc.stdout[-2000:])
        if proc.stderr:
            print(proc.stderr[-2000:], file=sys.stderr)
        if proc.returncode and not allow_failure:
            write_json(out / "finalization-manifest.json", {"status": "failed", "failed_step": name, "steps": records})
            raise SystemExit(proc.returncode or 2)
        return proc.returncode

    common = ["--case", args.case, "--paragraphs", args.paragraphs, "--work", args.work]
    if args.baseline:
        common += ["--baseline", args.baseline]
    if args.candidates:
        common += ["--candidates", args.candidates]
    run("01-assemble-prequery", [sys.executable, str(script_dir / "kg_tool.py"), "assemble", *common, "--out", str(prequery)])
    run("02-execute-queries", [sys.executable, str(script_dir / "kg_tool.py"), "query", "--graph", str(prequery), "--queries", args.queries, "--out", str(executed)])
    run("03-assemble-final", [sys.executable, str(script_dir / "kg_tool.py"), "assemble", *common, "--queries", str(executed), "--out", str(result_path)])
    run("04-export", [sys.executable, str(script_dir / "export_graph.py"), "--result", str(result_path), "--out", str(out)])
    render_code = run("05-render", [sys.executable, str(script_dir / "render_graph.py"), "--result", str(result_path), "--out", str(out)], allow_failure=True)
    if render_code:
        result = read_json(result_path)
        result["status"] = "partial" if args.require_preview else "success_with_warnings"
        result["status_detail"] = str(result.get("status_detail", "")) + " Preview rendering failed; see preview-manifest.json."
        write_json(result_path, result)

    validate_command = [sys.executable, str(script_dir / "validate_result.py"), "--case", args.case, "--paragraphs", args.paragraphs, "--result", str(result_path), "--check-files", "--strict"]
    if args.baseline:
        validate_command += ["--baseline", args.baseline]
    validation_code = run("06-validate", validate_command, allow_failure=True)
    if validation_code:
        result = read_json(result_path)
        if result.get("status") in {"success", "success_with_warnings"}:
            result["status"] = "partial"
            result["status_detail"] = "Strict validation failed; see validation-report.json and the recorded failing paths. Partial artifacts are preserved for repair."
            write_json(result_path, result)
            validation_code = run("07-validate-after-honest-downgrade", validate_command, allow_failure=True)

    status = "completed" if validation_code == 0 and (render_code == 0 or not args.require_preview) else "failed"
    manifest = {"schema_version": "literature-kg/finalization-v2", "status": status, "result": str(result_path), "validation_exit_code": validation_code, "render_exit_code": render_code, "steps": records}
    write_json(out / "finalization-manifest.json", manifest)
    print(json.dumps({"status": status, "result": str(result_path), "validation_report": str(out / "validation-report.json"), "manifest": str(out / "finalization-manifest.json")}, ensure_ascii=False, indent=2))
    return 0 if status == "completed" else 1


if __name__ == "__main__":
    sys.exit(main())
