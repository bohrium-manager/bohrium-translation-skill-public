#!/usr/bin/env python3
"""Small, dependency-free reader/checker for Harbor case output_contract values.

The official case is authoritative. This module handles common field-list and
JSON-Schema-like forms; unsupported constraints are reported for agent review,
never silently treated as valid.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

SCHEMA_KEYS = {
    "$schema", "$ref", "title", "description", "type", "properties", "required",
    "items", "enum", "const", "format", "additionalProperties", "oneOf", "anyOf",
    "allOf", "minimum", "maximum", "minLength", "maxLength", "minItems", "maxItems",
    "pattern", "examples", "example", "notes", "fields", "required_fields",
    "result_json_fields", "result_json", "schema",
}
TYPES = {
    "object": dict, "array": list, "string": str, "boolean": bool,
    "integer": int, "number": (int, float), "null": type(None),
}
REVIEW_ONLY = ("$ref",)


def _reject_constant(value: str) -> None:
    raise ValueError(f"Non-standard JSON constant {value} is forbidden")


def load_json(path: str | Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8-sig"), parse_constant=_reject_constant)


def root_schema(case: dict[str, Any]) -> tuple[Any, dict[str, Any] | None]:
    raw = case.get("output_contract")
    if not isinstance(raw, dict):
        return raw, None
    for key in ("result_json", "schema"):
        if isinstance(raw.get(key), (dict, list)):
            return raw[key], raw
    return raw, raw


def required_names(raw: Any) -> list[str]:
    names: list[str] = []
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, str):
                names.append(item)
            elif isinstance(item, dict) and item.get("required", True):
                name = item.get("name") or item.get("key") or item.get("field")
                if name:
                    names.append(str(name))
    elif isinstance(raw, dict):
        for key in ("required", "required_fields", "result_json_fields"):
            value = raw.get(key)
            if isinstance(value, list):
                for item in value:
                    if isinstance(item, str):
                        names.append(item)
                    elif isinstance(item, dict) and item.get("required", True):
                        name = item.get("name") or item.get("key") or item.get("field")
                        if name:
                            names.append(str(name))
        fields = raw.get("fields")
        if isinstance(fields, dict):
            names.extend(str(k) for k in fields)
        elif isinstance(fields, list):
            for item in fields:
                if isinstance(item, str):
                    names.append(item)
                elif isinstance(item, dict) and item.get("required", True):
                    name = item.get("name") or item.get("key") or item.get("field")
                    if name:
                        names.append(str(name))
    return list(dict.fromkeys(names))


def initial_value(spec: Any) -> Any:
    """Conservative placeholder for an early partial result, never a final answer."""
    if not isinstance(spec, dict):
        return None
    if "const" in spec:
        return spec["const"]
    if isinstance(spec.get("enum"), list) and spec["enum"]:
        return None  # Do not invent an enum choice.
    typ = spec.get("type")
    if isinstance(typ, list):
        typ = next((x for x in typ if x != "null"), "null")
    return {"object": {}, "array": [], "string": "", "boolean": None,
            "integer": None, "number": None, "null": None}.get(typ)


def initial_result(case: dict[str, Any], base: dict[str, Any]) -> dict[str, Any]:
    result = dict(base)
    raw, container = root_schema(case)
    required = required_names(raw) + required_names(container or {})
    if isinstance(raw, dict) and isinstance(raw.get("properties"), dict):
        for name, spec in raw["properties"].items():
            if name not in result and name in required_names(raw):
                result[name] = initial_value(spec)
    if isinstance(raw, dict) and not (set(raw) & SCHEMA_KEYS):
        for name, spec in raw.items():
            if name not in result:
                result[name] = initial_value(spec)
    for name in required:
        result.setdefault(name, None)
    return result


def _type_ok(value: Any, expected: Any) -> bool:
    if isinstance(expected, list):
        return any(_type_ok(value, item) for item in expected)
    if not isinstance(expected, str) or expected not in TYPES:
        return True
    if expected in ("integer", "number") and isinstance(value, bool):
        return False
    if expected == "boolean" and not isinstance(value, bool):
        return False
    return isinstance(value, TYPES[expected])


def _as_spec(spec: Any) -> Any:
    return {"type": spec} if isinstance(spec, str) and spec in TYPES else spec


def _check(spec: Any, value: Any, path: str, errors: list[str], review: list[str]) -> None:
    spec = _as_spec(spec)
    if not isinstance(spec, dict):
        review.append(f"{path}: free-form contract directive requires agent review")
        return
    if "$ref" in spec:
        review.append(f"{path}: unresolved $ref requires agent/schema resolution")
    if "allOf" in spec and isinstance(spec["allOf"], list):
        for child in spec["allOf"]:
            _check(child, value, path, errors, review)
    for keyword, wanted, label in (("anyOf", False, "anyOf"), ("oneOf", True, "oneOf")):
        if isinstance(spec.get(keyword), list):
            matches = 0
            for child in spec[keyword]:
                sub_errors: list[str] = []; sub_review: list[str] = []
                _check(child, value, path, sub_errors, sub_review)
                if not sub_errors and not sub_review: matches += 1
            if (keyword == "anyOf" and matches == 0) or (keyword == "oneOf" and matches != 1):
                errors.append(f"{path}: failed {label}; matching schemas={matches}")
    if "const" in spec and value != spec["const"]:
        errors.append(f"{path}: expected const {spec['const']!r}")
    if isinstance(spec.get("enum"), list) and value not in spec["enum"]:
        errors.append(f"{path}: {value!r} not in enum {spec['enum']}")
    if "type" in spec:
        expected_types = spec["type"] if isinstance(spec["type"], list) else [spec["type"]]
        if any(not isinstance(t, str) or t not in TYPES for t in expected_types):
            review.append(f"{path}: unknown type declaration {spec['type']!r}")
        elif not _type_ok(value, spec["type"]):
            errors.append(f"{path}: expected type {spec['type']!r}, got {type(value).__name__}")
            return
    if isinstance(value, str):
        if isinstance(spec.get("pattern"), str):
            try:
                if re.search(spec["pattern"], value) is None:
                    errors.append(f"{path}: string does not match pattern {spec['pattern']!r}")
            except re.error:
                review.append(f"{path}: invalid regex pattern requires review")
        if isinstance(spec.get("minLength"), int) and len(value) < spec["minLength"]:
            errors.append(f"{path}: length {len(value)} < minLength={spec['minLength']}")
        if isinstance(spec.get("maxLength"), int) and len(value) > spec["maxLength"]:
            errors.append(f"{path}: length {len(value)} > maxLength={spec['maxLength']}")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if isinstance(spec.get("minimum"), (int, float)) and value < spec["minimum"]:
            errors.append(f"{path}: value {value} < minimum={spec['minimum']}")
        if isinstance(spec.get("maximum"), (int, float)) and value > spec["maximum"]:
            errors.append(f"{path}: value {value} > maximum={spec['maximum']}")
    if isinstance(value, list):
        if isinstance(spec.get("minItems"), int) and len(value) < spec["minItems"]:
            errors.append(f"{path}: has {len(value)} items, minItems={spec['minItems']}")
        if isinstance(spec.get("maxItems"), int) and len(value) > spec["maxItems"]:
            errors.append(f"{path}: has {len(value)} items, maxItems={spec['maxItems']}")
        if isinstance(spec.get("items"), (dict, str)):
            for i, item in enumerate(value):
                _check(spec["items"], item, f"{path}[{i}]", errors, review)
    if isinstance(value, dict):
        for name in required_names({"required": spec.get("required", [])}):
            if name not in value:
                errors.append(f"{path}: missing required key {name!r}")
        props = spec.get("properties")
        if isinstance(props, dict):
            for name, child in props.items():
                if name in value:
                    _check(child, value[name], f"{path}.{name}", errors, review)
        if spec.get("additionalProperties") is False:
            allowed = set(props) if isinstance(props, dict) else set()
            for name in value:
                if name not in allowed:
                    errors.append(f"{path}: additional property {name!r} is forbidden")


def field_specs(box: Any) -> list[tuple[str, Any]]:
    """Yield field constraints from list, fields-map and plain-map contracts."""
    rows: list[tuple[str, Any]] = []
    if isinstance(box, list):
        for entry in box:
            if isinstance(entry, dict):
                name = entry.get("name") or entry.get("key") or entry.get("field")
                if name: rows.append((str(name), entry))
    elif isinstance(box, dict):
        fields = box.get("fields")
        if isinstance(fields, dict):
            rows.extend((str(name), spec) for name, spec in fields.items())
        elif isinstance(fields, list):
            rows.extend(field_specs(fields))
        if box and not (set(box) & SCHEMA_KEYS):
            rows.extend((str(name), spec) for name, spec in box.items())
    return rows


def verify_contract(case: dict[str, Any], result: Any) -> dict[str, Any]:
    errors: list[str] = []
    review: list[str] = []
    if not isinstance(result, dict):
        return {"passed": False, "errors": ["result.json root must be an object"], "review": []}
    if "case_id" not in case or "case_id" not in result:
        errors.append("case.json and result.json must both contain case_id")
    elif result["case_id"] != case["case_id"] or type(result["case_id"]) is not type(case["case_id"]):
        errors.append("case_id exact value/type mismatch")
    raw, container = root_schema(case)
    if isinstance(raw, dict):
        _check(raw, result, "result", errors, review)
    elif isinstance(raw, list):
        for name in required_names(raw):
            if name not in result:
                errors.append(f"result: missing contract field {name!r}")
    elif raw is not None:
        review.append("Unstructured output_contract requires manual review")
    for box in (raw, container):
        if box is None:
            continue
        for name in required_names(box):
            if name not in result:
                errors.append(f"result: missing contract field {name!r}")
        for name, spec in field_specs(box):
            if name not in result:
                # List/fields entries may be optional; plain maps are required.
                if isinstance(box, dict) and not (set(box) & SCHEMA_KEYS):
                    errors.append(f"result: missing plain contract key {name!r}")
            else:
                _check(spec, result[name], f"result.{name}", errors, review)
    return {
        "passed": not errors,
        "error_count": len(errors),
        "review_count": len(review),
        "errors": list(dict.fromkeys(errors)),
        "review": list(dict.fromkeys(review)),
    }


def project_status(requested: str, raw: Any) -> str:
    """Map internal status to the first compatible contract enum, preserving honesty."""
    schema = raw if isinstance(raw, dict) else {}
    for key in ("result_json", "schema"):
        if isinstance(schema.get(key), (dict, list)):
            schema = schema[key]
            break
    if not isinstance(schema, dict): return requested
    status_spec = schema.get("properties", {}).get("status", {}) if isinstance(schema.get("properties"), dict) else {}
    if not status_spec:
        status_spec = next((spec for name, spec in field_specs(schema) if name == "status"), {})
    if isinstance(status_spec, str): status_spec = {"type": status_spec}
    if not isinstance(status_spec, dict): return requested
    aliases = {
        "success": ["success", "completed", "complete", "ok"],
        "partial": ["partial", "partially_completed", "incomplete"],
        "unable_to_determine": ["unable_to_determine", "unverifiable", "unknown", "not_reported"],
        "failed": ["failed", "error", "refused"],
    }
    candidates = aliases.get(requested, [requested])
    if status_spec.get("const") in candidates:
        return status_spec["const"]
    enum = status_spec.get("enum")
    if isinstance(enum, list):
        for candidate in candidates:
            if candidate in enum: return candidate
    pattern = status_spec.get("pattern")
    if isinstance(pattern, str):
        try:
            for candidate in candidates:
                if re.search(pattern, candidate): return candidate
        except re.error:
            pass
    return requested


def self_test() -> None:
    case = {
        "case_id": "synthetic-contract",
        "output_contract": {
            "type": "object", "required": ["case_id", "status", "items"],
            "properties": {
                "case_id": {"type": "string"},
                "status": {"type": "string", "enum": ["completed", "partial"]},
                "items": {"type": "array", "minItems": 1,
                          "items": {"type": "object", "required": ["id"],
                                    "properties": {"id": {"type": "string"}}}},
            },
        },
    }
    good = {"case_id": "synthetic-contract", "status": "partial", "items": [{"id": "x"}]}
    assert verify_contract(case, good)["passed"]
    bad = {"case_id": 4, "status": "success", "items": []}
    assert verify_contract(case, bad)["error_count"] >= 3
    assert project_status("success", case["output_contract"]) == "completed"
    field_case = {"case_id": "fields", "output_contract": [
        {"name": "case_id", "type": "string"},
        {"name": "status", "type": "string", "enum": ["partial"]},
        {"name": "items", "type": "array", "minItems": 1},
    ]}
    field_bad = {"case_id": "fields", "status": "bogus", "items": []}
    assert verify_contract(field_case, field_bad)["error_count"] >= 2
    plain_case = {"case_id": "plain", "output_contract": {
        "case_id": "string", "status": {"type": "string", "enum": ["partial"]}}}
    assert not verify_contract(plain_case, {"case_id": "plain", "status": "bogus"})["passed"]
    nested_list = {"case_id": "nested", "output_contract": {"result_json": ["case_id", "status", "items"]}}
    assert not verify_contract(nested_list, {"case_id": "nested"})["passed"]
    assert project_status("success", {"status": {"const": "completed"}}) == "completed"
    assert project_status("success", {"status": {"pattern": "^completed$"}}) == "completed"
    print("contract self-test passed")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("case", nargs="?")
    ap.add_argument("result", nargs="?")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        self_test()
        raise SystemExit(0)
    if not args.case or not args.result:
        ap.error("provide CASE.json RESULT.json or --self-test")
    report = verify_contract(load_json(args.case), load_json(args.result))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    raise SystemExit(0 if report["passed"] else 1)
