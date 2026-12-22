"""
Evaluation runner.

Runs the pipeline on the 10 synthetic cases in ``data/`` and scores it
against ``evaluation/ground_truth.py``. The default run is fully
deterministic and needs no API key. Pass ``--llm`` to also enable the
optional Groq stage (needs ``GROQ_API_KEY`` and requirements-llm.txt).

Scoring, stated plainly:
- Primary: binary per case, did the pipeline flag drift or not. This
  rewards flagging a case for the wrong reason and does not penalize
  extra findings, so it is an optimistic number on its own.
- Secondary: violation-type agreement. FIELD_NAME_MISMATCH and
  RESPONSE_FIELD_RENAME in the ground truth describe the same
  phenomenon, so both map to one RESPONSE_FIELD family before scoring.
  Extra or missing types count against this score.

The 10 cases are synthetic, nine with one planted violation and one
clean case, and the detector rules were developed against them. Treat
the scores as a regression check, not as evidence about unseen code.
"""

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from evaluation.ground_truth import GROUND_TRUTH
from pipeline.orchestrator import run_validation

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "data")
REPORTS_DIR = os.path.join(ROOT, "reports")

TYPE_FAMILIES = {
    "FIELD_NAME_MISMATCH": "RESPONSE_FIELD",
    "RESPONSE_FIELD_RENAME": "RESPONSE_FIELD",
}


def load_case(case_id: str) -> tuple:
    spec_path = os.path.join(DATA_DIR, "specs", f"{case_id}.yaml")
    service_path = os.path.join(DATA_DIR, "services", f"{case_id}.py")
    with open(spec_path, encoding="utf-8") as handle:
        spec = handle.read()
    with open(service_path, encoding="utf-8") as handle:
        code = handle.read()
    return spec, code


def _family(violation_type: str) -> str:
    return TYPE_FAMILIES.get(violation_type, violation_type)


def _metrics(tp, fp, fn):
    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0
    return round(precision, 3), round(recall, 3), round(f1, 3)


def run_evaluation(cases: list, use_llm: bool = False,
                   write_reports: bool = True) -> dict:
    results = []
    if write_reports:
        os.makedirs(REPORTS_DIR, exist_ok=True)

    label = "deterministic+llm" if use_llm else "deterministic"
    print("\n" + "=" * 65)
    print(f"PIPELINE EVALUATION - {label}")
    print("=" * 65)

    for case_id in cases:
        print(f"\n  [{case_id}] Running pipeline...", flush=True)
        spec, code = load_case(case_id)
        if use_llm and results:
            time.sleep(8)  # stay inside free-tier rate limits
        result = run_validation(case_id=case_id, spec_content=spec,
                                code_content=code, use_llm=use_llm)

        if write_reports:
            report_path = os.path.join(REPORTS_DIR, f"{case_id}_report.md")
            with open(report_path, "w", encoding="utf-8") as handle:
                handle.write(result["markdown_report"])

        truth = GROUND_TRUTH[case_id]
        predicted = result["detected_violation"]
        actual = truth["has_violations"]
        if predicted and actual:
            case_label = "TP"
        elif predicted and not actual:
            case_label = "FP"
        elif not predicted and actual:
            case_label = "FN"
        else:
            case_label = "TN"

        predicted_types = sorted({_family(v["type"]) for v in result["violations"]})
        actual_types = sorted({_family(v["type"]) for v in truth["violations"]})
        results.append({
            "case_id": case_id,
            "label": case_label,
            "detected": predicted,
            "actual": actual,
            "violation_count": result["violation_count"],
            "predicted_types": predicted_types,
            "actual_types": actual_types,
            "elapsed_seconds": result["elapsed_seconds"],
        })
        print(f"    {case_label} | violations={result['violation_count']} | "
              f"actual={actual} | {result['elapsed_seconds']}s")
        for violation in result["violations"]:
            print(f"       - [{violation['type']}] {violation['endpoint']}")

    tp = sum(1 for r in results if r["label"] == "TP")
    fp = sum(1 for r in results if r["label"] == "FP")
    fn = sum(1 for r in results if r["label"] == "FN")
    tn = sum(1 for r in results if r["label"] == "TN")
    precision, recall, f1 = _metrics(tp, fp, fn)
    avg_time = sum(r["elapsed_seconds"] for r in results) / len(results)

    type_tp = sum(len(set(r["predicted_types"]) & set(r["actual_types"])) for r in results)
    type_fp = sum(len(set(r["predicted_types"]) - set(r["actual_types"])) for r in results)
    type_fn = sum(len(set(r["actual_types"]) - set(r["predicted_types"])) for r in results)
    type_precision, type_recall, type_f1 = _metrics(type_tp, type_fp, type_fn)

    print("\n" + "=" * 65)
    print("RESULTS SUMMARY (binary per case)")
    print("=" * 65)
    print(f"  TP={tp}  FP={fp}  FN={fn}  TN={tn}")
    print(f"  Precision : {precision:.3f}")
    print(f"  Recall    : {recall:.3f}")
    print(f"  F1 Score  : {f1:.3f}")
    print(f"  Avg time  : {avg_time:.3f}s per case")
    print("  Violation-type agreement (secondary): "
          f"TP={type_tp} FP={type_fp} FN={type_fn} F1={type_f1:.3f}")
    print("=" * 65)

    summary = {
        "method": label,
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "avg_time_seconds": round(avg_time, 3),
        "type_level": {
            "tp": type_tp, "fp": type_fp, "fn": type_fn,
            "precision": type_precision,
            "recall": type_recall,
            "f1": type_f1,
        },
        "per_case_results": results,
    }

    out_name = "llm_results.json" if use_llm else "results.json"
    out_path = os.path.join(ROOT, "evaluation", out_name)
    with open(out_path, "w", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=2)
    print(f"\n  Results saved to: {out_path}")
    if write_reports:
        print(f"  Reports saved to: {REPORTS_DIR}/")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", nargs="*", default=None,
                        help="Specific cases to run, e.g. case_01 case_02")
    parser.add_argument("--llm", action="store_true",
                        help="Also run the optional Groq stage (needs GROQ_API_KEY)")
    args = parser.parse_args()
    selected = args.cases or [f"case_{i:02d}" for i in range(1, 11)]
    run_evaluation(selected, use_llm=args.llm)
