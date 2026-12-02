#!/usr/bin/env python3
"""Offline positive and adversarial tests; uses only synthetic data."""
import copy
import json
import os
import sys
import tempfile
import hashlib
import shutil
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from verify_notes import validate_notes, numbers_supported  # noqa: E402
from compile_notes import compile_outputs  # noqa: E402
from note_tools import search, compare, tokens  # noqa: E402
import run_all  # noqa: E402
from patch_notes import apply_patch  # noqa: E402
from build_ppt import paginate_slides  # noqa: E402


def block(bid, text):
    return {"id": bid, "text": text, "kind": "text"}


def fixture():
    parsed = {
        "source": {"pdf": "/synthetic/paper.pdf", "page_count": 3, "sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"},
        "warnings": [],
        "pages": [
            {"page": 1, "blocks": [block("p01-b001", "1. Introduction"),
                                   block("p01-b002", "We ask whether controlled power improves prediction. The dataset contains 450 samples from three sites.")]},
            {"page": 2, "blocks": [block("p02-b001", "2. Methods"),
                                   block("p02-b002", "We apply the calibrated model at 200 W and evaluate held-out predictions.")]},
            {"page": 3, "blocks": [block("p03-b001", "3. Results"),
                                   block("p03-b002", "Accuracy is 66.24% at 200 W, compared with 60.00% for the baseline. The calibrated model therefore improves prediction under this setting.")]},
        ],
        "structure": {"title": {"text": "Synthetic calibration study", "block": "p01-b001"},
                      "abstract": None, "authors": {}, "figures": [], "tables": [], "formulas": [],
                      "sections": [
                          {"number": "1.", "title": "Introduction", "page": 1, "block": "p01-b001"},
                          {"number": "2.", "title": "Methods", "page": 2, "block": "p02-b001"},
                          {"number": "3.", "title": "Results", "page": 3, "block": "p03-b003"}]},
    }
    # Correct a deliberate typo above through normal fixture construction.
    parsed["structure"]["sections"][2]["block"] = "p03-b001"

    def ev(bid, quote): return [{"block": bid, "quote": quote}]
    notes = {
        "schema": "evidence-linked-notes/2.0", "case_id": "SYNTHETIC-01", "source_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        "doc": {"title": "Synthetic calibration study", "paper_type": "empirical", "language": "en",
                "notes_language": "en", "one_sentence": "Accuracy is 66.24% at 200 W.",
                "evidence": ev("p03-b002", "Accuracy is 66.24% at 200 W")},
        "paper_card": {
            "research_question": {"status": "reported", "text": "Does controlled power improve prediction?",
                                  "evidence": ev("p01-b002", "We ask whether controlled power improves prediction.")},
            "data_materials": {"status": "reported", "text": "The dataset contains 450 samples.",
                               "evidence": ev("p01-b002", "The dataset contains 450 samples")},
            "methods": {"status": "reported", "text": "The calibrated model is applied at 200 W.",
                        "conditions": "Held-out predictions are evaluated.",
                        "evidence": ev("p02-b002", "We apply the calibrated model at 200 W and evaluate held-out predictions.")},
            "main_findings": [{"status": "reported", "text": "Accuracy is 66.24% at 200 W.",
                               "evidence": ev("p03-b002", "Accuracy is 66.24% at 200 W")}],
            "conclusions": {"status": "reported", "text": "The calibrated model improves prediction under this setting.",
                            "evidence": ev("p03-b002", "The calibrated model therefore improves prediction under this setting.")},
            "limitations": {"status": "not_reported", "reason": "The synthetic source contains no limitation statement."},
        },
        "section_notes": [
            {"section_id": "p01-b001", "number": "1.", "title": "Introduction", "status": "reported",
             "purpose": "Defines the prediction question.", "method": "", "results": "Reports the study dataset.",
             "conclusion": "Establishes the evaluation context.", "link": "Leads to the model design.",
             "evidence": ev("p01-b002", "We ask whether controlled power improves prediction."),
             "key_points": [{"text": "The study asks about controlled power.",
                             "evidence": ev("p01-b002", "We ask whether controlled power improves prediction.")}]},
            {"section_id": "p02-b001", "number": "2.", "title": "Methods", "status": "reported",
             "purpose": "Specifies the calibration procedure.", "method": "Uses 200 W.",
             "results": "Defines held-out evaluation.", "conclusion": "Fixes the test protocol.", "link": "Follows the question.",
             "evidence": ev("p02-b002", "We apply the calibrated model at 200 W and evaluate held-out predictions."),
             "key_points": [{"text": "The protocol uses controlled calibration.",
                             "evidence": ev("p02-b002", "We apply the calibrated model at 200 W")}]},
            {"section_id": "p03-b001", "number": "3.", "title": "Results", "status": "reported",
             "purpose": "Reports predictive performance.", "method": "", "results": "Accuracy reaches 66.24%.",
             "conclusion": "Calibration improves this setting.", "link": "Answers the opening question.",
             "evidence": ev("p03-b002", "Accuracy is 66.24% at 200 W"),
             "key_points": [{"text": "Accuracy is 66.24%.", "evidence": ev("p03-b002", "Accuracy is 66.24%")}]},
        ],
        "knowledge_points": [
            {"id": "KP-1", "type": "concept", "term": "calibrated model", "aliases": ["calibration"],
             "text": "The model used for held-out prediction.", "evidence": ev("p02-b002", "the calibrated model")},
            {"id": "KP-2", "type": "variable", "term": "power", "aliases": [],
             "text": "The controlled experimental setting.", "evidence": ev("p02-b002", "model at 200 W and evaluate")}, 
            {"id": "KP-3", "type": "metric", "term": "accuracy", "aliases": [],
             "text": "The reported predictive metric.", "evidence": ev("p03-b002", "Accuracy is 66.24%")},
        ],
        "contract_answers": {}, "unreported": [], "uncertainty": [], "change_records": [],
    }
    case = {"case_id": "SYNTHETIC-01", "output_contract": {
        "paper_card": {"type": "object"}, "section_notes": {"type": "array"},
        "knowledge_points": {"type": "array"}, "evidence": {"type": "array"},
        "summary": {"type": "string"}, "status": {"type": "string"}}}
    return parsed, notes, case


def codes(report): return {e["code"] for e in report["errors"]}


def main():
    parsed, notes, case = fixture()
    report, values = validate_notes(notes, parsed, case)
    assert report["status"] == "pass", json.dumps(report["errors"], indent=2)
    assert report["derived_run_status"] == "success"
    assert not report["contract_coverage"]["missing"]
    checks = []

    def expect_full(name, mutate, code):
        candidate, candidate_parsed, candidate_case = copy.deepcopy(notes), copy.deepcopy(parsed), copy.deepcopy(case)
        mutate(candidate, candidate_parsed, candidate_case)
        r, _ = validate_notes(candidate, candidate_parsed, candidate_case)
        assert code in codes(r), (name, code, r["errors"])
        assert r["derived_run_status"] != "success", name
        checks.append(name)

    def expect(name, mutate, code):
        expect_full(name, lambda n, _p, _c: mutate(n), code)

    def expect_warning(name, mutate, code):
        candidate = copy.deepcopy(notes); mutate(candidate)
        r, _ = validate_notes(candidate, parsed, case)
        assert code in {w["code"] for w in r["warnings"]}, (name, r["warnings"])
        assert r["derived_run_status"] == "success", (name, r["errors"])
        checks.append(name)

    expect("stale_source", lambda n: n.update(source_sha256="old"), "SOURCE_HASH")
    expect("fabricated_quote", lambda n: n["paper_card"]["research_question"]["evidence"][0].update(quote="A fabricated quotation."), "QUOTE_UNRESOLVED")
    expect("relocated_quote", lambda n: n["paper_card"]["research_question"]["evidence"][0].update(block="p03-b002"), "QUOTE_RELOCATED")
    expect("fabricated_number", lambda n: n["paper_card"]["main_findings"][0].update(text="Accuracy is 99.99%."), "NUMBER")
    expect("unit_mismatch", lambda n: n["paper_card"]["methods"].update(text="The calibrated model is applied at 200 V."), "NUMBER")
    expect("unknown_unit_mismatch", lambda n: n["paper_card"]["methods"].update(text="The calibrated model is applied at 200 volts."), "NUMBER")
    expect("missing_section", lambda n: n["section_notes"].pop(1), "SECTION_MISSING")
    expect("hollow_section", lambda n: n["section_notes"][0].update(purpose="", results="", conclusion="", key_points=[]), "SECTION_PURPOSE")
    expect_warning("purpose_only", lambda n: n["section_notes"][2].update(key_points=[]), "SECTION_KEY_POINTS")
    expect_warning("boilerplate", lambda n: n["section_notes"][1].update(purpose=n["section_notes"][0]["purpose"]), "SECTION_BOILERPLATE")
    expect_warning("near_boilerplate", lambda n: n["section_notes"][1].update(purpose=n["section_notes"][0]["purpose"] + " additionally"), "SECTION_BOILERPLATE")
    expect_warning("duplicate_term", lambda n: n["knowledge_points"][1].update(term="accuracy"), "KP_DUPLICATE")
    expect_warning("alias_conflict", lambda n: n["knowledge_points"][1].update(aliases=["calibration"]), "KP_ALIAS_CONFLICT")
    expect_warning("invalid_related", lambda n: n["knowledge_points"][1].update(related=["KP-404"]), "KP_RELATED")
    expect("wrong_schema", lambda n: n.update(schema="wrong"), "SCHEMA")
    expect("false_not_reported", lambda n: n["paper_card"]["research_question"].update(status="not_reported", reason="x", text="", evidence=[]), "NOT_REPORTED_REASON")
    expect_warning("long_false_not_reported", lambda n: n["paper_card"]["research_question"].update(status="not_reported", reason="Checked all sections and found no explicit question.", text="", evidence=[]), "NOT_REPORTED_CONTRADICTION")
    expect("false_anchor_page", lambda n: n["paper_card"]["research_question"]["evidence"][0].update(page=999), "ANCHOR_PAGE")
    link_notes = copy.deepcopy(notes); link_notes["section_notes"][2]["link"] = "Section 3 follows the method."
    link_report, _ = validate_notes(link_notes, parsed, case)
    assert link_report["status"] == "pass"; checks.append("section_link_not_numeric_claim")
    expect("nonfinite", lambda n: n["knowledge_points"][0].update(score=float("nan")), "NONFINITE")

    def omitted(n, _p, _c):
        n["section_notes"][2].update(status="omitted", omission_reason="not useful", purpose="", results="", conclusion="", evidence=[], key_points=[])
    expect_full("substantive_omitted", omitted, "SECTION_OMITTED_SUBSTANTIVE")

    def short_omitted(n, p, _c):
        p["pages"][2]["blocks"][1]["text"] = "Short result."
        n["section_notes"][2].update(status="omitted", omission_reason="The section is short and intentionally omitted.", purpose="", results="", conclusion="", evidence=[], key_points=[])
    expect_full("short_substantive_omitted", short_omitted, "SECTION_OMITTED_SUBSTANTIVE")

    def cross_section(n, _p, _c):
        sec = n["section_notes"][2]
        sec.update(results="Reports a qualitative result.", conclusion="States a qualitative conclusion.",
                   evidence=[{"block": "p01-b002", "quote": "We ask whether controlled power improves prediction."}],
                   key_points=[{"text": "A result-specific key point.", "evidence": [{"block": "p01-b002", "quote": "We ask whether controlled power improves prediction."}]}])
    expect_full("cross_section_evidence", cross_section, "SECTION_EVIDENCE_SCOPE")

    def unit_scale(n, p, _c):
        p["pages"][1]["blocks"].append({"id": "p02-b003", "text": "The separate instrument operates at 200 mV under calibration.", "kind": "text"})
        n["paper_card"]["methods"].update(text="The calibrated model is applied at 200 MV.",
            evidence=[{"block": "p02-b003", "quote": "The separate instrument operates at 200 mV under calibration."}])
    expect_full("unit_scale_MV_mV", unit_scale, "NUMBER")

    def unit_rate(n, p, _c):
        p["pages"][1]["blocks"].append({"id": "p02-b003", "text": "The scan setting is 200 nm under calibration.", "kind": "text"})
        n["paper_card"]["methods"].update(text="The scan rate is 200 nm/min.",
            evidence=[{"block": "p02-b003", "quote": "The scan setting is 200 nm under calibration."}])
    expect_full("compound_unit_nm_min", unit_rate, "NUMBER")
    expect_full("missing_parsed_hash", lambda _n, p, _c: p["source"].pop("sha256"), "SOURCE_HASH_MISSING")
    expect_full("fake_section", lambda n, _p, _c: n["section_notes"].append({"section_id": "p03-b002", "number": "99", "title": "invented", "status": "reported", "purpose": "Invented extra section", "evidence": [], "key_points": []}), "SECTION_UNKNOWN")
    expect_full("missing_contract", lambda _n, _p, c: c["output_contract"].update(unknown_answer={"type": "object"}), "CONTRACT_MISSING")
    expect_full("known_contract_override", lambda n, _p, _c: n["contract_answers"].update(paper_card={"status": "reported", "text": "Contradictory replacement.", "evidence": [{"block": "p01-b002", "quote": "We ask whether controlled power improves prediction."}]}), "CONTRACT_OVERRIDE")

    def bad_array(n, _p, c):
        c["output_contract"]["custom_array"] = {"type": "array", "items": {"type": "string"}}
        n["contract_answers"]["custom_array"] = {"text": "A string answer with evidence.", "evidence": [{"block": "p01-b002", "quote": "We ask whether controlled power improves prediction."}]}
    array_notes, array_case = copy.deepcopy(notes), copy.deepcopy(case)
    bad_array(array_notes, parsed, array_case)
    array_report, array_values = validate_notes(array_notes, parsed, array_case)
    assert array_report["status"] == "pass" and array_values["custom_array"] == ["A string answer with evidence."]
    checks.append("contract_array_string_projection")
    honest_notes, honest_case = copy.deepcopy(notes), copy.deepcopy(case)
    honest_case["output_contract"]["unknown_answer"] = {"type": "string"}
    honest_notes["contract_answers"]["unknown_answer"] = {"status": "not_reported", "reason": "Checked abstract, methods, results and conclusions; not stated."}
    honest_report, honest_values = validate_notes(honest_notes, parsed, honest_case)
    assert honest_report["status"] == "pass" and honest_values["unknown_answer"].startswith("未报告：")
    checks.append("honest_not_reported_contract")
    expect_full("required_outside_properties", lambda _n, _p, c: c.update(output_contract={"type": "object", "properties": {"summary": {"type": "string"}}, "required": ["summary", "required_unknown"]}), "CONTRACT_MISSING")

    def nested_number(n, _p, c):
        c["output_contract"]["custom_object"] = {"type": "object"}
        n["contract_answers"]["custom_object"] = {"text": "A supported answer.", "details": "Fabricated 999.99 MV result.", "evidence": [{"block": "p03-b002", "quote": "Accuracy is 66.24% at 200 W"}]}
    expect_full("nested_contract_number", nested_number, "NUMBER")
    assert not numbers_supported("1234.5 V", ["1,234.5 V"])
    checks.append("thousands_decimal_unit")
    assert not numbers_supported("Accuracy is 66.2%.", ["Accuracy is 66.24%"])
    assert not numbers_supported("The improvement is 7.7 percentage points.", ["Accuracy is 80.5% versus 72.8% for the baseline."])
    assert not numbers_supported("The instrument operates at 200-W power.", ["The instrument operates at 200 W."])
    assert not numbers_supported("BLEU 分数达到 28.4。", ["The model establishes a BLEU score of 28.4."])
    assert not numbers_supported("句法分析 F1 为 91.3。", ["The parser obtains F1 91.3 on the held-out set."])
    assert not numbers_supported("英法 3600 万句；另用 40K 训练句和 300K 步。", ["English-French used 36M sentences, 40K training sentences and 300K steps."])
    assert not numbers_supported("在 8 张 GPU 上训练 12 小时。", ["trained on eight GPUs for twelve hours"])
    assert not numbers_supported("WSJ-only 达 91.3 F1。", ["Transformer (4 layers) WSJ only, discriminative 91.3"], ["Table 4: Parser Training WSJ 23 F1 Transformer (4 layers) WSJ only, discriminative 91.3"])
    assert not numbers_supported("编码器有 6 层。", ["The encoder is composed of N = 6 identical layers."], ["The encoder is composed of N = 6 identical layers."])
    assert not numbers_supported("见 Table 2 与 §6.1。", ["A result is discussed elsewhere."])
    assert numbers_supported("训练 3.5 天。", ["The big model trained for twelve hours."])
    checks.extend(["rounding_tolerance", "derived_percentage_points", "hyphenated_unit", "metric_prefix_units", "count_scale_equivalence", "english_number_words", "table_header_metric_context", "section_number_exclusion"])
    expect_full("unread_page", lambda _n, p, _c: p["pages"].append({"page": 4, "no_text_layer": True, "blocks": []}), "UNREAD_PAGES")
    expect("summary_required_by_contract", lambda n: n["doc"].update(one_sentence=""), "SUMMARY_MISSING")

    registry_notes = copy.deepcopy(notes)
    registry_notes["evidence_registry"] = {"E1": copy.deepcopy(registry_notes["paper_card"]["research_question"]["evidence"][0])}
    registry_notes["paper_card"]["research_question"]["evidence"] = [{"evidence_id": "E1"}]
    registry_report, _ = validate_notes(registry_notes, parsed, case)
    assert registry_report["status"] == "pass", registry_report["errors"]
    patched = apply_patch(registry_notes, {"section_notes": [{"section_id": "p01-b001", "purpose": "Defines the prediction question and its evaluation setting."}]}, "test patch")
    assert patched["section_notes"][0]["purpose"].endswith("evaluation setting.") and patched["source_sha256"] == notes["source_sha256"]
    try:
        apply_patch(patched, {"source_sha256": "wrong"}); raise AssertionError("source patch should fail")
    except ValueError:
        pass
    checks.extend(["evidence_registry", "sparse_section_patch", "patch_source_guard"])
    paginated = paginate_slides([{"title": "Long", "lines": ["方法" * 300] + ["KP-%02d" % i for i in range(24)], "notes": []}])
    assert len(paginated) > 2 and sum(len(s["lines"]) for s in paginated) > 24
    checks.append("ppt_no_silent_truncation")
    with tempfile.TemporaryDirectory() as reading_dir:
        reading_parsed = Path(reading_dir) / "parsed.json"; reading_parsed.write_text(json.dumps(parsed), encoding="utf-8")
        reading = subprocess.run([sys.executable, str(ROOT / "scripts" / "digest.py"), "--parsed", str(reading_parsed), "--reading-pack", "--max-chars", "100"], capture_output=True, text=True, timeout=30)
        assert reading.returncode == 0 and "READING_PACK_CURSOR=0" in reading.stdout and "NEXT_OFFSET=" in reading.stdout
    checks.append("global_reading_pack_cursor")

    optional_case = copy.deepcopy(case)
    optional_case["output_contract"] = {"type": "object", "properties": {"summary": {"type": "string"}, "optional_extra": {"type": "string"}}, "required": []}
    optional_report, optional_values = validate_notes(copy.deepcopy(notes), copy.deepcopy(parsed), optional_case)
    assert "CONTRACT_MISSING" not in codes(optional_report) and "CONTRACT_SHAPE" not in codes(optional_report)
    assert optional_values["optional_extra"] is None
    checks.append("optional_contract_property")
    optional_card_notes = copy.deepcopy(notes)
    for key in ("novelty", "preconditions", "contributions", "reported_metrics"):
        optional_card_notes["paper_card"][key] = {"status": "reported", "text": "", "conditions": "", "evidence": []}
    optional_card_report, _ = validate_notes(optional_card_notes, parsed, case)
    assert optional_card_report["status"] == "pass", optional_card_report["errors"]
    checks.append("optional_card_fields_may_stay_empty")
    verification_case = copy.deepcopy(case)
    verification_case["output_contract"]["verification"] = {"type": "object", "required": ["status"], "properties": {"status": {"type": "string"}}}
    verification_report, verification_values = validate_notes(copy.deepcopy(notes), copy.deepcopy(parsed), verification_case)
    assert verification_report["status"] == "pass" and verification_values["verification"]["status"] == "pass"
    checks.append("final_verification_contract_projection")

    assert tokens("光") == ["光"] and "光" in tokens("光学调制")
    assert "法结" not in tokens("方法。结果")
    checks.extend(["single_cjk_search", "cjk_punctuation_boundary"])

    with tempfile.TemporaryDirectory() as td:
        result = compile_outputs(notes, parsed, case, report, values, td)
        assert result["status"] == "success"
        for name in ("result.json", "notes.json", "paper_card.json", "verification.json"):
            json.loads((Path(td) / name).read_text(encoding="utf-8"), parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))
        for name in ("knowledge_points.jsonl", "search_index.jsonl"):
            for line in (Path(td) / name).read_text(encoding="utf-8").splitlines():
                json.loads(line, parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))
        rows = search(str(Path(td) / "search_index.jsonl"), "calibration", k=3)
        assert rows and rows[0]["id"], "search returned no result"
        compared = compare([str(Path(td) / "notes.json"), str(Path(td) / "notes.json")], ["research_question", "limitations"])
        assert len(compared) == 2 and compared[0]["research_question"] and compared[0]["verification"] == "pass"

        # A bad entry is excluded without discarding other verified notes.
        bad_notes = copy.deepcopy(notes)
        bad_notes["paper_card"]["research_question"]["evidence"][0]["quote"] = "fabricated quote"
        bad_report, bad_values = validate_notes(bad_notes, parsed, case)
        compile_outputs(bad_notes, parsed, case, bad_report, bad_values, td)
        assert search(str(Path(td) / "search_index.jsonl"), "calibration", k=3)
        indexed = [json.loads(x) for x in (Path(td) / "search_index.jsonl").read_text(encoding="utf-8").splitlines()]
        assert next(x for x in indexed if x["id"] == "CARD.research_question.0")["usable"] is False
        assert next(x for x in indexed if x["id"] == "CARD.methods.0")["usable"] is True
        (Path(td) / "search_index.jsonl").write_text(json.dumps({"id": "OLD", "term": "calibration", "text": "calibration", "run_status": "partial", "verification_status": "fail"}) + "\n", encoding="utf-8")
        assert not search(str(Path(td) / "search_index.jsonl"), "calibration", k=3)
        checks.extend(["per_entry_search_gate", "legacy_index_fail_closed"])

    # CLI-level source binding, failure invalidation and real PPT/render path.
    with tempfile.TemporaryDirectory() as td:
        root = Path(td); work = root / "work"; out = root / "out"; work.mkdir(); out.mkdir()
        pdf = root / "declared.pdf"; pdf.write_bytes(b"synthetic PDF bytes for hash binding")
        (root / "decoy.pdf").write_bytes(b"z" * 100)
        chosen, _other, method = run_all.discover_pdf({"pdf": "declared.pdf"}, str(root), case_path=str(root / "case.json"))
        assert chosen == str(pdf) and method == "case.json"
        parsed_cli = copy.deepcopy(parsed); notes_cli = copy.deepcopy(notes)
        digest = hashlib.sha256(pdf.read_bytes()).hexdigest()
        parsed_cli["source"].update(pdf=str(pdf), sha256=digest); notes_cli["source_sha256"] = digest
        (root / "case.json").write_text(json.dumps(case), encoding="utf-8")
        (work / "parsed.json").write_text(json.dumps(parsed_cli), encoding="utf-8")
        (work / "notes.json").write_text(json.dumps(notes_cli), encoding="utf-8")
        cli = [sys.executable, str(ROOT / "scripts" / "run_all.py")]
        proc = subprocess.run(cli + ["finalize", "--case", str(root / "case.json"), "--work", str(work), "--out", str(out), "--allow-partial"], capture_output=True, text=True, timeout=240)
        assert proc.returncode == 0, proc.stderr
        final = json.loads((out / "result.json").read_text(encoding="utf-8"))
        renderer_available = bool(shutil.which("soffice") or shutil.which("libreoffice")) and bool(shutil.which("pdftoppm"))
        if renderer_available:
            assert final["status"] == "success", (final.get("verification") or {}).get("errors")
            assert Path(out / "previews" / "deck.pdf").is_file()
            assert len(list((out / "previews").glob("slide-*.png"))) == 9
            with zipfile.ZipFile(out / "deck.pptx") as zf:
                notes_xml = "".join(zf.read(n).decode("utf-8") for n in zf.namelist() if n.startswith("ppt/notesSlides/notesSlide") and n.endswith(".xml"))
                assert "p01-b002" in notes_xml and "p-" not in notes_xml
            checks.append("real_ppt_pdf_png_pipeline")
        else:
            assert final["status"] == "success" and any(w["code"] == "ARTIFACT_PREVIEW" for w in (final.get("verification") or {}).get("warnings", []))
            checks.append("renderer_unavailable_preserves_core")

        # Core notes survive a PPT failure; optional deck failure is only a warning.
        if (out / "deck.pptx").exists(): (out / "deck.pptx").unlink()
        (out / "deck.pptx").mkdir()
        proc = subprocess.run(cli + ["finalize", "--case", str(root / "case.json"), "--work", str(work), "--out", str(out), "--allow-partial"], capture_output=True, text=True, timeout=60)
        ppt_failure = json.loads((out / "result.json").read_text(encoding="utf-8"))
        assert proc.returncode == 0 and ppt_failure["status"] == "success" and (out / "notes.md").is_file()
        assert any(w["code"] == "PPT" for w in ppt_failure["verification"]["warnings"])
        # Unlisted stale previews never enter the public artifact manifest.
        (out / "previews" / "slide-99.png").write_bytes(b"OLD")
        proc = subprocess.run(cli + ["finalize", "--case", str(root / "case.json"), "--work", str(work), "--out", str(out), "--no-ppt", "--no-render", "--allow-partial"], capture_output=True, text=True, timeout=60)
        artifact_names = {x["path"] for x in json.loads((out / "artifact_manifest.json").read_text(encoding="utf-8"))["artifacts"]}
        assert proc.returncode == 0 and "previews/slide-99.png" not in artifact_names
        # Corrupt JSON produces an honest partial with the complete contract, not an empty result.
        (work / "notes.json").write_text("{broken", encoding="utf-8")
        proc = subprocess.run(cli + ["finalize", "--case", str(root / "case.json"), "--work", str(work), "--out", str(out), "--no-ppt", "--no-render", "--allow-partial"], capture_output=True, text=True, timeout=60)
        recovered = json.loads((out / "result.json").read_text(encoding="utf-8"))
        assert proc.returncode == 0 and recovered["status"] == "partial" and recovered["case_id"] == case["case_id"]
        assert set(recovered["output_contract"]) == set(case["output_contract"])
        # Replacing the PDF invalidates the old binding.
        (work / "notes.json").write_text(json.dumps(notes_cli), encoding="utf-8")
        pdf.write_bytes(b"changed source bytes")
        proc = subprocess.run(cli + ["finalize", "--case", str(root / "case.json"), "--work", str(work), "--out", str(out), "--no-ppt", "--no-render", "--allow-partial"], capture_output=True, text=True, timeout=60)
        assert proc.returncode == 0 and json.loads((out / "result.json").read_text())["status"] == "partial"
        checks.extend(["relative_pdf_discovery", "core_before_ppt", "stale_artifact_excluded_from_manifest", "malformed_json_partial_recovery", "current_pdf_hash_binding"])

    print("SELFTEST PASS: positive pipeline + %d adversarial/integration checks + search/compare" % len(checks))
    print("Synthetic fixtures only; no official cases or platform score claims.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
