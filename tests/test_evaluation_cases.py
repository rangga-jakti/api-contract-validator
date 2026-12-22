"""The 10 bundled synthetic cases, scored the way evaluation does."""

import os

import pytest

from evaluation.ground_truth import GROUND_TRUTH
from evaluation.run_evaluation import TYPE_FAMILIES, load_case
from pipeline.orchestrator import run_validation

CASES = [f"case_{i:02d}" for i in range(1, 11)]


@pytest.mark.parametrize("case_id", CASES)
def test_bundled_case_binary_detection(case_id):
    spec, code = load_case(case_id)
    result = run_validation(case_id, spec, code)
    assert result["detected_violation"] is GROUND_TRUTH[case_id]["has_violations"]


@pytest.mark.parametrize("case_id", CASES)
def test_bundled_case_type_family_found(case_id):
    spec, code = load_case(case_id)
    result = run_validation(case_id, spec, code)
    predicted = {TYPE_FAMILIES.get(v["type"], v["type"]) for v in result["violations"]}
    for expected in GROUND_TRUTH[case_id]["violations"]:
        family = TYPE_FAMILIES.get(expected["type"], expected["type"])
        assert family in predicted, f"{case_id}: missing {family}, got {predicted}"


def test_clean_case_has_zero_violations():
    spec, code = load_case("case_08")
    result = run_validation("case_08", spec, code)
    assert result["violation_count"] == 0


def test_no_answer_comments_left_in_case_data():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for case_id in CASES:
        with open(os.path.join(root, "data", "services", f"{case_id}.py")) as handle:
            assert "VIOLATION" not in handle.read()
