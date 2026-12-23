"""
API Contract Validator - command line entry point.

Usage:
    # Validate one spec/code pair (deterministic, no API key):
    python main.py validate --spec path/to/spec.yaml --code path/to/service.py

    # Same, with the optional Groq stage (needs GROQ_API_KEY):
    python main.py validate --spec ... --code ... --llm

    # Score the pipeline on the 10 bundled synthetic cases:
    python main.py evaluate

    # Score the naive regex baseline on the same cases:
    python main.py baseline

    # Print baseline vs pipeline results side by side:
    python main.py compare

Exit codes for validate: 0 = no drift found, 1 = drift found,
2 = usage or input error. That makes validate usable as a CI gate.
"""

import argparse
import json
import os
import sys

ALL_CASES = [f"case_{i:02d}" for i in range(1, 11)]


def cmd_evaluate(args):
    from evaluation.run_evaluation import run_evaluation
    run_evaluation(args.cases or ALL_CASES, use_llm=args.llm)
    return 0


def cmd_baseline(args):
    from baseline.baseline_validator import evaluate_baseline
    evaluate_baseline(args.cases or ALL_CASES)
    return 0


def cmd_validate(args):
    from pipeline.orchestrator import run_validation

    for path, flag in ((args.spec, "--spec"), (args.code, "--code")):
        if not os.path.isfile(path):
            print(f"Error: {flag} file not found: {path}", file=sys.stderr)
            return 2
    with open(args.spec, encoding="utf-8") as handle:
        spec_content = handle.read()
    with open(args.code, encoding="utf-8") as handle:
        code_content = handle.read()

    case_id = os.path.splitext(os.path.basename(args.spec))[0]
    print(f"\nValidating: {args.spec} vs {args.code}")
    try:
        result = run_validation(
            case_id=case_id,
            spec_content=spec_content,
            code_content=code_content,
            use_llm=args.llm,
        )
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    print("\n" + "=" * 60)
    print(result["markdown_report"])
    print("=" * 60)
    print(f"\nViolations found: {result['violation_count']}")
    print(f"Method: {result['method']}")
    print(f"Time: {result['elapsed_seconds']}s")
    return 1 if result["detected_violation"] else 0


def cmd_compare(args):
    baseline_path = "evaluation/baseline_results.json"
    pipeline_path = "evaluation/results.json"
    if not os.path.exists(baseline_path) or not os.path.exists(pipeline_path):
        print("Run 'baseline' and 'evaluate' first to generate results.")
        return 2
    with open(baseline_path, encoding="utf-8") as handle:
        baseline = json.load(handle)
    with open(pipeline_path, encoding="utf-8") as handle:
        pipeline = json.load(handle)

    print("\n" + "=" * 60)
    print("BASELINE vs PIPELINE COMPARISON")
    print("=" * 60)
    print(f"{'Metric':<25} {'Baseline':>10} {'Pipeline':>10} {'Change':>10}")
    print("-" * 60)
    for label, key in (
        ("F1 Score", "f1"),
        ("Precision", "precision"),
        ("Recall", "recall"),
        ("Avg Time (s)", "avg_time_seconds"),
    ):
        base_val = baseline.get(key, 0)
        pipe_val = pipeline.get(key, 0)
        change = pipe_val - base_val
        sign = "+" if change >= 0 else ""
        print(f"  {label:<23} {base_val:>10.3f} {pipe_val:>10.3f} {sign}{change:>9.3f}")
    print("-" * 60)
    print(f"  {'TP/FP/FN/TN':<23} "
          f"{baseline['tp']}/{baseline['fp']}/{baseline['fn']}/{baseline['tn']:<3}   "
          f"{pipeline['tp']}/{pipeline['fp']}/{pipeline['fn']}/{pipeline['tn']:<3}")
    print("=" * 60)
    print("Note: binary per-case scoring on 10 synthetic cases. "
          "See README evaluation section for limits.")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="API Contract Validator: OpenAPI spec drift detection "
                    "for Python FastAPI-style services."
    )
    subparsers = parser.add_subparsers(dest="command")

    p_eval = subparsers.add_parser("evaluate", help="Score the pipeline on the bundled cases")
    p_eval.add_argument("--cases", nargs="*")
    p_eval.add_argument("--llm", action="store_true",
                        help="Also run the optional Groq stage (needs GROQ_API_KEY)")

    p_base = subparsers.add_parser("baseline", help="Score the naive regex baseline")
    p_base.add_argument("--cases", nargs="*")

    p_val = subparsers.add_parser("validate", help="Validate a single spec+code pair")
    p_val.add_argument("--spec", required=True, help="Path to OpenAPI YAML spec")
    p_val.add_argument("--code", required=True, help="Path to Python FastAPI service")
    p_val.add_argument("--llm", action="store_true",
                       help="Also run the optional Groq stage (needs GROQ_API_KEY)")

    subparsers.add_parser("compare", help="Print baseline vs pipeline comparison")

    args = parser.parse_args(argv)
    handlers = {
        "evaluate": cmd_evaluate,
        "baseline": cmd_baseline,
        "validate": cmd_validate,
        "compare": cmd_compare,
    }
    handler = handlers.get(args.command)
    if handler is None:
        parser.print_help()
        return 2
    return handler(args)


if __name__ == "__main__":
    sys.exit(main())
