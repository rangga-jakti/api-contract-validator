# API Contract Validator

Detect drift between an OpenAPI 3.0 spec and the Python FastAPI-style
service that is supposed to implement it, before API consumers find it
for you.

Spec drift is quiet: a field gets renamed in a refactor, a required
field becomes optional, a new endpoint ships without documentation, a
required security header is never checked. Comparing YAML against
Python source by hand is tedious and easy to get wrong, and simple
grep scripts miss anything hidden in helper functions or models.

This tool parses both sides into structured facts and compares them
with deterministic rules. It runs fully offline with no API key. An
optional LLM stage can cross-check the same structured summaries when
you explicitly ask for it.

Originally built for the micro1 Frontier Engineering Challenge 2026.

## Quick start

Requires Python 3.10+.

```bash
git clone https://github.com/rangga-jakti/api-contract-validator.git
cd api-contract-validator
pip install -r requirements.txt

# Validate one spec/code pair (exit 1 when drift is found, 0 when clean)
python main.py validate --spec data/specs/case_01.yaml --code data/services/case_01.py
python main.py validate --spec data/specs/case_08.yaml --code data/services/case_08.py

# Score the pipeline and the naive baseline on the 10 bundled cases
python main.py evaluate
python main.py baseline
python main.py compare
```

Example output for `case_01`, where the spec requires `email` but the
code makes it optional:

```text
Validating: data/specs/case_01.yaml vs data/services/case_01.py

============================================================
# API Contract Validation Report: case_01

## Summary
1 violation(s) found by the deterministic checks.

## Violations Found
1. **MISSING_REQUIRED_PARAM** on `POST /users` (confidence: HIGH)

## Details
### MISSING_REQUIRED_PARAM: POST /users
- Spec: Request field 'email' is required.
- Code: Model CreateUserRequest defines 'email' as Optional[str] with default None.
- Evidence: Spec required includes 'email', model marks it optional.
============================================================

Violations found: 1
Method: deterministic
```

`validate` exit codes: `0` clean, `1` drift found, `2` usage or input
error, so it can gate a CI job directly.

## How it works

```text
OpenAPI YAML + Python service
         |
         v
  Spec parser        PyYAML only. Endpoints, params, request bodies,
                     response fields, local $ref resolution.
         |
         v
  Code analyzer      Python ast only, code is never executed.
                     Routes (incl. APIRouter prefixes, async handlers),
                     Pydantic models, return dict keys from helpers,
                     HTTPException raises, string enum values.
         |
         v
  Detector           Deterministic rules over the two structured
                     summaries. Same input, same output, every run.
         |
         v
  Report writer      Markdown report: what drifted, evidence, fix hint.
```

The detector checks:

| Rule | What it catches |
|---|---|
| `UNDOCUMENTED_ENDPOINT` / `MISSING_ENDPOINT` | Route sets differ between spec and code |
| `MISSING_REQUIRED_PARAM` | Spec-required body field is optional or absent in the Pydantic model |
| `STATUS_CODE_MISMATCH` | Declared success status is not in the spec |
| `RESPONSE_FIELD_RENAME` | Spec response field never appears in any dict the module returns |
| `PARAM_NAME_MISMATCH` | Query or path parameter names differ from the handler |
| `SECURITY_MISSING` | Required spec header has no matching handler parameter |
| `BEHAVIOR_CONTRADICTION` | Spec body is optional, handler or its helper raises HTTP 400 |
| `TYPE_MISMATCH` | Spec field type contradicts a literal or enum value the code returns |

Each finding carries the spec fact, the code fact, the evidence used,
and a confidence level. `MEDIUM` findings are review prompts, not
proof, because static analysis cannot see runtime behavior.

## Optional LLM stage

The deterministic pipeline is the default and needs nothing beyond
PyYAML. If you want a second opinion, `--llm` sends the structured
summaries (never raw source files) to Groq and merges any extra
findings with the deterministic ones:

```bash
pip install -r requirements-llm.txt
export GROQ_API_KEY=your-key-here
export GROQ_MODEL=your-model-name   # optional, has a default
python main.py validate --spec spec.yaml --code service.py --llm
python main.py evaluate --llm
```

Honest notes on this stage:

- Without the package or the key, `--llm` fails with a clear error
  instead of silently falling back.
- LLM findings are shape-checked before merging, but their content is
  not verified. Treat them as suggestions to review.
- The evaluation numbers below are from the deterministic pipeline,
  run locally. No LLM results are claimed here because the current
  numbers were not produced with a live key.

## Evaluation

Ten synthetic cases live in `data/`: nine services with one planted
violation each, one clean service. `evaluation/ground_truth.py` holds
the known answers. A naive regex baseline (`baseline/`) is scored on
the same cases for comparison.

Results from a local deterministic run:

| Metric | Regex baseline | This pipeline |
|---|---|---|
| F1, binary per case | 0.714 | 1.000 |
| Precision | 1.000 | 1.000 |
| Recall | 0.556 | 1.000 |
| TP / FP / FN / TN | 5/0/4/1 | 9/0/0/1 |
| Avg time per case | about 0.002s | about 0.004s |

Read those numbers with their limits:

- **Small synthetic set.** Ten hand-made cases, one clean case. A
  perfect score here says little about a large real codebase.
- **Rules were developed against these cases.** The bundled cases are
  a regression suite. They prove the rules still fire, not that the
  rules generalize to drift shapes nobody planted.
- **Binary scoring is generous.** Flagging a case counts as correct
  even for the wrong reason, and extra findings are not penalized.
  The baseline, for example, flags the webhook case because a spec
  401 status has no matching decorator, not because it noticed the
  missing header check. The evaluation therefore also reports
  violation-type agreement: the pipeline scores F1 0.947 there
  (TP=9, FP=1, FN=0), the one extra finding being a real response
  field drift in the pagination case that the ground truth does not
  list separately.
- **The baseline is intentionally naive.** A field name appearing
  anywhere in the file counts as present, which is exactly how grep
  style checks behave and exactly why they miss renames hidden in
  helpers.

## Limits

- Python FastAPI-style services only: route decorators, Pydantic
  models, dict returns. Flask, Django, and other languages are out of
  scope.
- Static analysis only. Return fields built dynamically, for example
  `return build_response(data)` with no dict literal anywhere, are
  invisible. Response fields are matched by leaf name across the
  whole module, so a field returned by the wrong endpoint can mask a
  missing field on the right one.
- Handlers taking a plain `dict` body or an imported model cannot be
  checked for required fields.
- Only local `$ref` references are resolved. External spec files,
  `allOf` composition, and callbacks are not handled.
- One file per service. Cross-module helpers and models are not
  followed.

## Project layout

```text
main.py                  CLI: validate, evaluate, baseline, compare
tools/spec_parser.py     OpenAPI YAML to structured contract
tools/code_analyzer.py   Python AST to structured code facts
pipeline/detector.py     Deterministic drift rules
pipeline/report.py       Markdown report writer
pipeline/orchestrator.py Pipeline stages, optional LLM stage
baseline/                Naive regex comparison point
evaluation/              Ground truth, scoring, results
data/specs/, data/services/   The 10 synthetic cases
reports/                 Per-case reports from the last evaluation run
tests/                   Parser, analyzer, detector, cases, CLI
```

## Development

```bash
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest -q
```

See `REPRODUCTION.md` for the full step-by-step run guide. MIT
licensed, see `LICENSE`.
