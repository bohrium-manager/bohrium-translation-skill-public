#!/usr/bin/env python3
"""Synthetic regression tests for the bundled translation tools.

All text and results are synthetic. This script does not run official cases and
does not estimate or predict a platform score.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent


def run(args: list[str], expected: int = 0) -> subprocess.CompletedProcess:
    proc = subprocess.run(args, capture_output=True, text=True)
    if proc.returncode != expected:
        raise AssertionError(f"command returned {proc.returncode}, expected {expected}: {' '.join(args)}\n{proc.stdout}\n{proc.stderr}")
    return proc


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="translation-skill-self-test-") as temp_name:
        root = Path(temp_name)
        input_dir, work, output = root / "input", root / "work", root / "output"
        input_dir.mkdir()
        case = {
            "case_id": "synthetic-translation-self-test",
            "materials": [{"path": str(input_dir / "paper.md"), "kind": "text"}],
            "output_contract": {"case_id": "preserve", "status": "answered|partial|insufficient_evidence|input_error",
                                "result": "main result", "claims": "evidence", "uncertainties": "limits"},
        }
        write_json(input_dir / "case.json", case)
        (input_dir / "paper.md").write_text(
            "# Abstract\n\n"
            "Graph neural networks (GNNs) were evaluated. The model did not significantly improve RMSE; "
            "the error remained 0.15 eV, as shown in Fig. 2 and Eq. (1) [1].\n\n"
            "The result may depend on the threshold p < 0.05. See https://doi.org/10.1000/xyz.1234.\n",
            encoding="utf-8",
        )
        segmented = work / "segmented_doc.json"
        run([sys.executable, str(SCRIPT_DIR / "prepare_translation.py"), "--input", str(input_dir),
             "--out", str(segmented)])
        doc = json.loads(segmented.read_text(encoding="utf-8"))
        assert len(doc["paragraphs"]) == 3, doc
        translations = [
            "摘要",
            "评估了图神经网络（GNNs）。该模型并未显著改善 RMSE；误差仍为 0.15 eV，如图 2 和式 (1) 所示 [1]。",
            "结果可能取决于阈值 p < 0.05。见 https://doi.org/10.1000/xyz.1234。",
        ]
        paragraphs = []
        for source, translation in zip(doc["paragraphs"], translations):
            paragraphs.append({"para_id": source["para_id"], "page": source["page"],
                               "source_text": source["source_text"], "translation": translation, "notes": "合成自测"})
        result = {
            "case_id": case["case_id"], "status": "answered",
            "result": {"term_table": [{"source_term": "GNNs", "translation": "图神经网络", "status": "locked"}],
                       "paragraphs": paragraphs, "artifact": "bilingual.md"},
            "claims": [{"kind": "数字", "evidence": "0.15 eV", "source_id": "P002", "location": "page 1"}],
            "uncertainties": [],
        }
        result_path = output / "result.json"
        write_json(result_path, result)
        run([sys.executable, str(SCRIPT_DIR / "render_bilingual.py"), "--result", str(result_path),
             "--segmented", str(segmented), "--out", str(output / "bilingual.md")])
        run([sys.executable, str(SCRIPT_DIR / "verify_translation.py"), "--result", str(result_path),
             "--segmented", str(segmented), "--case", str(input_dir / "case.json"),
             "--report", str(output / "qa_report.json")])

        bad = json.loads(json.dumps(result))
        bad["result"]["paragraphs"][1]["translation"] = (
            "评估了图神经网络（GNNs）。该模型能够显著改善 RMSE；误差仍为 0.50 eV，如图 2 和式 (1) 所示 [1]，新增 99 mg。"
        )
        write_json(result_path, bad)
        proc = run([sys.executable, str(SCRIPT_DIR / "verify_translation.py"), "--result", str(result_path),
                    "--segmented", str(segmented), "--case", str(input_dir / "case.json"),
                    "--report", str(output / "qa_bad.json")], expected=1)
        report = json.loads((output / "qa_bad.json").read_text(encoding="utf-8"))
        codes = {item["code"] for item in report["errors"]}
        required = {"negation_missing", "numbers", "units"}
        if not required.issubset(codes):
            raise AssertionError(f"negative test missed {required - codes}: {proc.stdout}")
        print(json.dumps({"passed": True, "tests": ["prepare/render/verify valid synthetic case",
                                                    "reject negation reversal", "reject changed number",
                                                    "reject added number and unit"],
                          "note": "Synthetic local regression only; not an official case or score."}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
