# API Contract Validation Report: case_07

## Summary
2 violation(s) found by the deterministic checks.

## Violations Found
1. **RESPONSE_FIELD_RENAME** on `GET /reports` (confidence: MEDIUM)
2. **PARAM_NAME_MISMATCH** on `GET /reports` (confidence: HIGH)

## Details
### RESPONSE_FIELD_RENAME: GET /reports
- Spec: Response field 'page' is documented.
- Code: No returned dict in the module has key 'page'.
- Evidence: Observed return keys include ['data', 'id', 'offset', 'title', 'total'].

### PARAM_NAME_MISMATCH: GET /reports
- Spec: Query params are ['page', 'limit'].
- Code: Handler list_reports takes ['offset', 'count'].
- Evidence: Spec query params missing from signature: ['page', 'limit'].

## Recommendation
Fix the code or update the spec for each finding above, then rerun the validator. Treat MEDIUM confidence findings as review prompts, not proof, because static analysis cannot see runtime behavior.
