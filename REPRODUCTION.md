# Reproduction Guide

Steps to reproduce the evaluation numbers in the README from a clean
environment. The default path is fully deterministic: no API key, no
network, same output every run.

## Requirements

- Python 3.10+
- PyYAML (the only runtime dependency)

Tested with Python 3.12. The bundled case services under `data/` are
static analysis inputs; they are never executed, so FastAPI itself is
not needed.

## Setup

```bash
git clone https://github.com/rangga-jakti/api-contract-validator.git
cd api-contract-validator
pip install -r requirements.txt
```

## Run the tests

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

## Run the deterministic evaluation

```bash
python main.py evaluate
```

Expected summary:

```text
RESULTS SUMMARY (binary per case)
  TP=9  FP=0  FN=0  TN=1
  Precision : 1.000
  Recall    : 1.000
  F1 Score  : 1.000
  Violation-type agreement (secondary): TP=9 FP=1 FN=0 F1=0.947
```

Average time per case is a few milliseconds and varies by machine.
Writes `evaluation/results.json` and one report per case in
`reports/`.

## Run the regex baseline

```bash
python main.py baseline
```

Expected summary: TP=5, FP=0, FN=4, TN=1, precision 1.000, recall
0.556, F1 0.714. Writes `evaluation/baseline_results.json`.

## Compare

```bash
python main.py compare
```

Prints baseline vs pipeline from the two result files above. Run
`evaluate` and `baseline` first.

## Validate a single pair

```bash
python main.py validate --spec data/specs/case_01.yaml --code data/services/case_01.py
echo $?   # 1, drift found

python main.py validate --spec data/specs/case_08.yaml --code data/services/case_08.py
echo $?   # 0, clean
```

Any OpenAPI 3.0 YAML spec and FastAPI-style Python file can be passed
the same way.

## Optional LLM stage

Not needed for any number above. To try it:

```bash
pip install -r requirements-llm.txt
export GROQ_API_KEY=your-key-here
export GROQ_MODEL=your-model-name   # optional, set a model your account offers
python main.py evaluate --llm
```

This adds an 8 second pause between cases for free-tier rate limits
and writes `evaluation/llm_results.json`. Results depend on the model
and are not part of the published numbers.

## Data

All evaluation data is synthetic, created for this project.

- `data/specs/case_01.yaml` to `case_10.yaml`: OpenAPI 3.0 specs
- `data/services/case_01.py` to `case_10.py`: FastAPI-style services
- `evaluation/ground_truth.py`: known violations used for scoring

Nine cases plant one violation each; `case_08` is clean. The detector
rules were developed against these cases, so treat the scores as a
regression check rather than a generalization claim. See the README
evaluation section for the full limits.
