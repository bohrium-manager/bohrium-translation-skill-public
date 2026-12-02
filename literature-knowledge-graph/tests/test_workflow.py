#!/usr/bin/env python3
"""End-to-end positive and negative tests for the synthetic fixture."""
import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
FIXTURE = ROOT / "examples" / "synthetic"
INPUT = FIXTURE / "input"


def run(command):
    return subprocess.run([str(x) for x in command], text=True, capture_output=True)


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


class WorkflowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="litkg-test-")
        cls.root = Path(cls.temp.name)
        cls.work = cls.root / "work"
        cls.out = cls.root / "output"
        steps = [
            [sys.executable, SCRIPTS / "prepare_materials.py", "--input", INPUT, "--work", cls.work, "--out", cls.out],
            [sys.executable, SCRIPTS / "kg_tool.py", "assemble", "--case", INPUT / "case.json", "--paragraphs", cls.work / "paragraphs.jsonl", "--work", FIXTURE / "graph.primary.work.json", "--out", cls.work / "primary-result.json"],
            [sys.executable, SCRIPTS / "kg_tool.py", "candidates", "--work", FIXTURE / "graph.work.json", "--out", cls.work / "alignment-candidates.json"],
            [sys.executable, SCRIPTS / "finalize.py", "--case", INPUT / "case.json", "--paragraphs", cls.work / "paragraphs.jsonl", "--work", FIXTURE / "graph.work.json", "--queries", FIXTURE / "queries.json", "--baseline", cls.work / "primary-result.json", "--candidates", cls.work / "alignment-candidates.json", "--out", cls.out, "--tmp", cls.work / "finalize", "--require-preview"],
        ]
        for step in steps:
            proc = run(step)
            if proc.returncode:
                raise RuntimeError(f"setup failed: {step}\n{proc.stdout}\n{proc.stderr}")
        cls.result_path = cls.out / "result.json"
        cls.result = read(cls.result_path)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def validate(self, result_path):
        return run([sys.executable, SCRIPTS / "validate_result.py", "--case", INPUT / "case.json", "--paragraphs", self.work / "paragraphs.jsonl", "--result", result_path, "--baseline", self.work / "primary-result.json", "--check-files", "--strict"])

    def test_positive_pipeline(self):
        report = read(self.out / "validation-report.json")
        self.assertTrue(report["valid"])
        self.assertEqual(report["counts"]["nodes"], 10)
        self.assertEqual(report["counts"]["edges"], 5)
        self.assertEqual(report["counts"]["queries"], 4)
        self.assertEqual(report["counts"]["errors"], 0)
        self.assertEqual(self.result["status"], "success")
        self.assertEqual(self.result["contract_coverage"]["missing"], [])

    def test_real_preview_and_lossless_graphml(self):
        preview = read(self.out / "preview-manifest.json")
        self.assertEqual(preview["status"], "rendered")
        self.assertEqual(preview["graph_sha256"], self.result["run_meta"]["graph_sha256"])
        graphml = (self.out / "graph.graphml").read_text(encoding="utf-8")
        self.assertIn("n_alphaparser_secondary", graphml)
        self.assertIn("secondary", graphml)
        self.assertIn("S1", graphml)

    def test_incremental_ids_and_query_receipts(self):
        self.assertEqual(self.result["incremental_update"]["removed"], [])
        alpha = next(n for n in self.result["graph"]["nodes"] if n["id"] == "n_alphaparser_primary")
        self.assertEqual(alpha["absorbed_ids"], ["n_alphaparser_secondary"])
        self.assertEqual({s["source_id"] for s in alpha["sources"]}, {"primary", "secondary"})
        for query in self.result["queries"]:
            self.assertEqual(query["execution"]["status"], "executed")
            self.assertEqual(query["execution"]["graph_sha256"], self.result["run_meta"]["graph_sha256"])

    def test_wrong_quote_is_rejected_during_assembly(self):
        work = copy.deepcopy(read(FIXTURE / "graph.work.json"))
        work["nodes"][0]["sources"][0]["quote"] = "this quote does not occur"
        path = self.root / "bad-quote.json"
        write(path, work)
        proc = run([sys.executable, SCRIPTS / "kg_tool.py", "assemble", "--case", INPUT / "case.json", "--paragraphs", self.work / "paragraphs.jsonl", "--work", path, "--out", self.root / "bad.json"])
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("not a contiguous substring", proc.stderr)

    def test_wrong_source_is_rejected(self):
        work = copy.deepcopy(read(FIXTURE / "graph.work.json"))
        work["nodes"][0]["sources"][0]["source_id"] = "secondary"
        path = self.root / "bad-source.json"
        write(path, work)
        proc = run([sys.executable, SCRIPTS / "kg_tool.py", "assemble", "--case", INPUT / "case.json", "--paragraphs", self.work / "paragraphs.jsonl", "--work", path, "--out", self.root / "bad.json"])
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("absent from the normalized corpus", proc.stderr)

    def test_pending_candidate_fails_strict_validation(self):
        result = copy.deepcopy(self.result)
        result["entity_alignment"]["candidates"][0]["review_status"] = "pending"
        result["status"] = "partial"
        path = self.root / "pending-result.json"
        write(path, result)
        proc = self.validate(path)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("still pending", proc.stdout)

    def test_fabricated_numeric_value_fails(self):
        result = copy.deepcopy(self.result)
        metric = next(n for n in result["graph"]["nodes"] if n["id"] == "n_f1_primary")
        metric["attributes"]["AlphaParser_F1"] = "0.99"
        result["status"] = "partial"
        path = self.root / "bad-number-result.json"
        write(path, result)
        proc = self.validate(path)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("numeric attribute", proc.stdout)

    def test_artifact_hash_tampering_fails(self):
        result = copy.deepcopy(self.result)
        result["artifacts"]["graph_json"]["sha256"] = "0" * 64
        result["status"] = "partial"
        path = self.root / "bad-artifact-hash-result.json"
        write(path, result)
        proc = self.validate(path)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("sha256 mismatch", proc.stdout)

    def test_query_must_match_final_graph(self):
        result = copy.deepcopy(self.result)
        result["graph"]["nodes"] = [n for n in result["graph"]["nodes"] if n["id"] != "n_chen"]
        result["status"] = "partial"
        path = self.root / "tampered-graph-result.json"
        write(path, result)
        proc = self.validate(path)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("final graph hash", proc.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
