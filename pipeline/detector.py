"""
Deterministic drift detector.

Compares the structured contract from ``tools.spec_parser`` with the
structured code facts from ``tools.code_analyzer`` using plain rules.
No network, no API key, same input gives the same output every run.

Rules, one violation dict per finding:
- UNDOCUMENTED_ENDPOINT / MISSING_ENDPOINT: endpoint set difference.
- MISSING_REQUIRED_PARAM: spec-required body field is optional or
  absent in the Pydantic model the handler accepts.
- STATUS_CODE_MISMATCH: declared success status is not in the spec.
- RESPONSE_FIELD_RENAME: a spec response field never appears in any
  dict the module returns (helpers and module constants included).
- PARAM_NAME_MISMATCH: spec query or path parameter names differ from
  the handler signature or route template.
- SECURITY_MISSING: a required spec header has no matching handler
  parameter.
- BEHAVIOR_CONTRADICTION: spec body is optional, yet the handler (or a
  helper it calls) raises HTTP 400.
- TYPE_MISMATCH: a spec field type contradicts a literal or enum value
  the code returns for that field name.

Known limit: response fields are matched by leaf name across the whole
module, so a field returned by the wrong endpoint can mask a missing
field on the right one. Findings therefore carry a confidence level.
"""

import re


def detect_violations(parsed_spec: dict, analyzed_code: dict) -> list:
    """Return a list of violation dicts for one spec/code pair."""
    violations = []

    spec_by_key = {}
    for ep in parsed_spec.get("endpoints", []):
        spec_by_key[_endpoint_key(ep["method"], ep["path"])] = ep
    code_by_key = {}
    for ep in analyzed_code.get("endpoints", []):
        code_by_key[_endpoint_key(ep["method"], ep["path"])] = ep

    for key, ep in sorted(code_by_key.items()):
        if key not in spec_by_key:
            violations.append(_violation(
                "UNDOCUMENTED_ENDPOINT", ep,
                spec_says="Endpoint is not documented in the spec.",
                code_does=f"Handler {ep['function_name']} registers this route.",
                evidence=f"{ep['method']} {ep['path']} in code, absent from spec paths.",
                confidence="HIGH",
            ))
    for key, ep in sorted(spec_by_key.items()):
        if key not in code_by_key:
            violations.append(_violation(
                "MISSING_ENDPOINT", ep,
                spec_says="Endpoint is documented in the spec.",
                code_does="No handler registers this route.",
                evidence=f"{ep['method']} {ep['path']} in spec, absent from code routes.",
                confidence="HIGH",
            ))

    observed_fields = _observed_response_fields(analyzed_code)
    for key in sorted(spec_by_key.keys() & code_by_key.keys()):
        spec_ep = spec_by_key[key]
        code_ep = code_by_key[key]
        violations.extend(_check_required_fields(spec_ep, code_ep, analyzed_code))
        violations.extend(_check_status_code(spec_ep, code_ep))
        violations.extend(_check_response_fields(spec_ep, code_ep, observed_fields))
        violations.extend(_check_param_names(spec_ep, code_ep))
        violations.extend(_check_headers(spec_ep, code_ep))
        violations.extend(_check_behavior(spec_ep, code_ep))
        violations.extend(_check_types(spec_ep, code_ep, analyzed_code))

    return violations


def _endpoint_key(method: str, path: str) -> tuple:
    """Match endpoints ignoring path parameter names, not positions."""
    normalized = re.sub(r"\{[^}]+\}", "{}", path)
    return (method.upper(), normalized)


def _violation(kind, endpoint, spec_says, code_does, evidence, confidence):
    return {
        "type": kind,
        "endpoint": f"{endpoint['method']} {endpoint['path']}",
        "spec_says": spec_says,
        "code_does": code_does,
        "evidence": evidence,
        "confidence": confidence,
    }


def _observed_response_fields(analyzed_code: dict) -> set:
    observed = set(analyzed_code.get("all_return_keys", []))
    for fields in analyzed_code.get("module_variables", {}).values():
        observed.update(fields)
    for ep in analyzed_code.get("endpoints", []):
        observed.update(ep.get("return_fields", []))
        observed.update(ep.get("module_var_fields", []))
    return observed


def _check_required_fields(spec_ep, code_ep, analyzed_code):
    request_body = spec_ep.get("request_body")
    if not request_body or not request_body["required_fields"]:
        return []
    model_name = code_ep["params"].get("body_model")
    model = analyzed_code.get("models", {}).get(model_name or "")
    if model is None:
        # Handler takes a dict or an imported model: cannot judge here.
        return []
    findings = []
    for field in request_body["required_fields"]:
        info = model["fields"].get(field)
        if info is None:
            findings.append(_violation(
                "MISSING_REQUIRED_PARAM", spec_ep,
                spec_says=f"Request field '{field}' is required.",
                code_does=f"Model {model_name} has no field '{field}'.",
                evidence=f"Spec required={request_body['required_fields']}, "
                         f"model fields={sorted(model['fields'])}.",
                confidence="HIGH",
            ))
        elif not info["required"]:
            findings.append(_violation(
                "MISSING_REQUIRED_PARAM", spec_ep,
                spec_says=f"Request field '{field}' is required.",
                code_does=f"Model {model_name} defines '{field}' as "
                          f"{info['type']} with default {info['default']}.",
                evidence=f"Spec required includes '{field}', model marks it optional.",
                confidence="HIGH",
            ))
    return findings


def _check_status_code(spec_ep, code_ep):
    success_codes = {
        int(code) for code in spec_ep["responses"]
        if code.isdigit() and 200 <= int(code) < 300
    }
    if not success_codes:
        return []
    declared = code_ep["declared_status_code"]
    if declared in success_codes:
        return []
    return [_violation(
        "STATUS_CODE_MISMATCH", spec_ep,
        spec_says=f"Success response status is {sorted(success_codes)}.",
        code_does=f"Handler declares status {declared}.",
        evidence=f"Spec responses={sorted(spec_ep['responses'])}, "
                 f"declared_status_code={declared}.",
        confidence="HIGH",
    )]


def _success_response_fields(spec_ep) -> dict:
    fields = {}
    for code, response in spec_ep["responses"].items():
        if code.isdigit() and 200 <= int(code) < 300:
            fields.update(response["fields"])
    return fields


def _leaf_name(dotted_path: str) -> str:
    return dotted_path.split(".")[-1].replace("[]", "")


def _check_response_fields(spec_ep, code_ep, observed_fields):
    findings = []
    for dotted_path in sorted(_success_response_fields(spec_ep)):
        leaf = _leaf_name(dotted_path)
        if leaf not in observed_fields:
            findings.append(_violation(
                "RESPONSE_FIELD_RENAME", spec_ep,
                spec_says=f"Response field '{dotted_path}' is documented.",
                code_does=f"No returned dict in the module has key '{leaf}'.",
                evidence=f"Observed return keys include "
                         f"{sorted(observed_fields)[:12]}.",
                confidence="MEDIUM",
            ))
    return findings


def _check_param_names(spec_ep, code_ep):
    findings = []
    spec_query = [p["name"] for p in spec_ep["query_params"]]
    code_args = [a["name"] for a in code_ep["params"]["all_args"]]
    missing_query = [name for name in spec_query if name not in code_args]
    if missing_query:
        findings.append(_violation(
            "PARAM_NAME_MISMATCH", spec_ep,
            spec_says=f"Query params are {spec_query}.",
            code_does=f"Handler {code_ep['function_name']} takes {code_args}.",
            evidence=f"Spec query params missing from signature: {missing_query}.",
            confidence="HIGH",
        ))

    spec_path_names = re.findall(r"\{(\w+)\}", spec_ep["path"])
    code_path_names = re.findall(r"\{(\w+)\}", code_ep["path"])
    if spec_path_names != code_path_names:
        findings.append(_violation(
            "PARAM_NAME_MISMATCH", spec_ep,
            spec_says=f"Path params are {spec_path_names}.",
            code_does=f"Route template uses {code_path_names}.",
            evidence=f"Spec path {spec_ep['path']} vs code path {code_ep['path']}.",
            confidence="HIGH",
        ))
    return findings


def _normalize_header(name: str) -> str:
    return name.lower().replace("-", "_")


def _check_headers(spec_ep, code_ep):
    findings = []
    code_headers = {
        _normalize_header(name) for name in code_ep["params"]["header_params"]
    }
    code_args = {
        _normalize_header(a["name"]) for a in code_ep["params"]["all_args"]
    }
    for header in spec_ep["header_params"]:
        if not header["required"]:
            continue
        normalized = _normalize_header(header["name"])
        if normalized not in code_headers and normalized not in code_args:
            findings.append(_violation(
                "SECURITY_MISSING", spec_ep,
                spec_says=f"Header '{header['name']}' is required.",
                code_does=f"Handler {code_ep['function_name']} accepts no "
                          f"matching header parameter.",
                evidence=f"Spec header_params={[h['name'] for h in spec_ep['header_params']]}, "
                         f"code header_params={code_ep['params']['header_params']}.",
                confidence="HIGH",
            ))
    return findings


def _check_behavior(spec_ep, code_ep):
    request_body = spec_ep.get("request_body")
    if not request_body or request_body["required"]:
        return []
    exceptions = code_ep["http_exceptions"] + code_ep.get("helper_http_exceptions", [])
    codes = [e["status_code"] for e in exceptions]
    if 400 not in codes:
        return []
    return [_violation(
        "BEHAVIOR_CONTRADICTION", spec_ep,
        spec_says="Request body is optional (required=false).",
        code_does="Handler or a helper it calls raises HTTP 400.",
        evidence=f"Raised status codes near handler: {codes}.",
        confidence="MEDIUM",
    )]


_SPEC_TO_PYTHON = {
    "integer": {"int"},
    "number": {"int", "float"},
    "string": {"str"},
    "boolean": {"bool"},
}


def _check_types(spec_ep, code_ep, analyzed_code):
    findings = []
    literal_types = analyzed_code.get("return_literal_types", {})
    for dotted_path, info in sorted(_success_response_fields(spec_ep).items()):
        leaf = _leaf_name(dotted_path)
        spec_type = info["type"].split("(")[0]
        expected = _SPEC_TO_PYTHON.get(spec_type)
        actual = literal_types.get(leaf)
        if expected is None or actual is None or actual in expected:
            continue
        findings.append(_violation(
            "TYPE_MISMATCH", spec_ep,
            spec_says=f"Field '{dotted_path}' has type {spec_type}.",
            code_does=f"Code returns a {actual} value for '{leaf}'.",
            evidence=f"Spec type={spec_type}, returned literal/enum type={actual}.",
            confidence="MEDIUM",
        ))
    return findings
