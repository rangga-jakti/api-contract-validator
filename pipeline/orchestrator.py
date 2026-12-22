"""
Validation pipeline orchestrator.

Stages:
  1. Spec parser (deterministic): OpenAPI YAML to structured contract.
  2. Code analyzer (deterministic): Python AST to structured code facts.
  3. Detector (deterministic rules): drift findings with evidence.
  4. Report writer (deterministic): markdown report.

An optional LLM stage can be enabled with ``use_llm=True``. It sends the
structured summaries (never raw source files) to Groq and merges any
extra findings with the deterministic ones. It needs the ``groq``
package and a ``GROQ_API_KEY`` environment variable; without either it
raises a clear error instead of silently pretending to have run. The
model name comes from ``GROQ_MODEL`` so it can be set to a model the
caller's account actually offers.
"""

import json
import os
import time
from datetime import datetime, timezone

from pipeline.detector import detect_violations
from pipeline.report import render_report
from tools.code_analyzer import analyze_code, format_code_summary
from tools.spec_parser import format_contract_summary, parse_spec

DEFAULT_MODEL = "qwen/qwen3.8-27b"


def run_validation(case_id: str, spec_content: str, code_content: str,
                   use_llm: bool = False, run_log_dir: str = None) -> dict:
    """
    Run the full pipeline for one spec/code pair.

    Returns a dict with ``detected_violation``, ``violations``,
    ``violation_count``, ``markdown_report``, ``elapsed_seconds``,
    ``method`` and a ``run_log`` list of stage records.
    """
    start = time.time()
    run_log = []

    def log(step, data):
        entry = {
            "step": step,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "elapsed_seconds": round(time.time() - start, 3),
            **data,
        }
        run_log.append(entry)
        return entry

    parsed_spec = parse_spec(spec_content)
    log("spec_parser_complete", {
        "endpoints_found": len(parsed_spec["endpoints"]),
        "endpoint_list": parsed_spec["endpoint_paths"],
        "error": parsed_spec.get("error"),
    })

    analyzed_code = analyze_code(code_content)
    log("code_analyzer_complete", {
        "endpoints_found": len(analyzed_code["endpoints"]),
        "endpoint_list": analyzed_code["endpoint_paths"],
        "models_found": sorted(analyzed_code["models"]),
        "error": analyzed_code.get("error"),
    })

    violations = detect_violations(parsed_spec, analyzed_code)
    log("detector_complete", {
        "method": "deterministic",
        "violations": len(violations),
    })

    method = "deterministic"
    if use_llm:
        llm_violations = _llm_detect(parsed_spec, analyzed_code)
        violations = _merge_violations(violations, llm_violations)
        method = "deterministic+llm"
        log("llm_detector_complete", {
            "llm_violations": len(llm_violations),
            "total_after_merge": len(violations),
        })

    report_text = render_report(case_id, violations, method=method)
    log("report_writer_complete", {"method": method})

    result = {
        "case_id": case_id,
        "detected_violation": len(violations) > 0,
        "violations": violations,
        "violation_count": len(violations),
        "markdown_report": report_text,
        "elapsed_seconds": round(time.time() - start, 3),
        "method": method,
        "run_log": run_log,
    }

    if run_log_dir:
        os.makedirs(run_log_dir, exist_ok=True)
        log_path = os.path.join(run_log_dir, f"{case_id}_run_log.json")
        with open(log_path, "w", encoding="utf-8") as handle:
            json.dump({"case_id": case_id, "run_log": run_log}, handle, indent=2)

    return result


def _merge_violations(primary: list, extra: list) -> list:
    merged = list(primary)
    seen = {(v["type"], v["endpoint"], v.get("spec_says", "")) for v in merged}
    for violation in extra:
        key = (violation["type"], violation["endpoint"], violation.get("spec_says", ""))
        if key not in seen:
            seen.add(key)
            merged.append(violation)
    return merged


def _llm_detect(parsed_spec: dict, analyzed_code: dict) -> list:
    """Ask Groq to cross-check the structured summaries for extra drift."""
    api_key = os.environ.get("GROQ_API_KEY", "")
    if not api_key:
        raise RuntimeError(
            "LLM stage requested but GROQ_API_KEY is not set. "
            "Run without the LLM flag for the deterministic pipeline, or "
            "set GROQ_API_KEY and install requirements-llm.txt."
        )
    try:
        from groq import Groq
    except ImportError as exc:
        raise RuntimeError(
            "LLM stage requested but the groq package is not installed. "
            "Install requirements-llm.txt, or run without the LLM flag."
        ) from exc

    prompt = _detector_prompt(
        format_contract_summary(parsed_spec),
        format_code_summary(analyzed_code),
    )
    client = Groq(api_key=api_key)
    model = os.environ.get("GROQ_MODEL", DEFAULT_MODEL)
    response = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        max_tokens=1500,
        temperature=0.1,
    )
    content = response.choices[0].message.content or ""
    return _parse_llm_violations(content)


def _detector_prompt(spec_summary: str, code_summary: str) -> str:
    return f"""You are a precise API contract validator. Find violations where code contradicts the OpenAPI spec.

SPEC CONTRACT (parsed from OpenAPI YAML):
{spec_summary}

CODE ANALYSIS (parsed from Python AST):
{code_summary}

Check for: required fields made optional, response field name drift,
status code drift, undocumented or missing endpoints, query or path
parameter name drift, required headers the handler ignores, optional
request bodies the handler rejects with HTTP 400, and field type drift.

Rules:
- Only report violations with direct evidence from the summaries above.
- Each violation needs a specific spec fact and a specific code fact.
- If everything matches, return an empty violations array.

Respond only with valid JSON:
{{
  "violations": [
    {{
      "type": "VIOLATION_TYPE",
      "endpoint": "METHOD /path",
      "spec_says": "exact fact from spec summary",
      "code_does": "exact fact from code summary",
      "evidence": "specific field or value from the analysis",
      "confidence": "HIGH|MEDIUM|LOW"
    }}
  ]
}}"""


def _parse_llm_violations(text: str) -> list:
    """Parse and shape-check LLM output; malformed entries are dropped."""
    cleaned = text.strip()
    if "```json" in cleaned:
        cleaned = cleaned.split("```json", 1)[1].split("```", 1)[0].strip()
    elif "```" in cleaned:
        cleaned = cleaned.split("```", 1)[1].split("```", 1)[0].strip()
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        return []
    raw = data.get("violations") if isinstance(data, dict) else None
    if not isinstance(raw, list):
        return []
    violations = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        if not item.get("type") or not item.get("endpoint"):
            continue
        violations.append({
            "type": str(item["type"]),
            "endpoint": str(item["endpoint"]),
            "spec_says": str(item.get("spec_says", "")),
            "code_does": str(item.get("code_does", "")),
            "evidence": str(item.get("evidence", "")),
            "confidence": str(item.get("confidence", "MEDIUM")),
            "source": "llm",
        })
    return violations
