# API Contract Validation Report: case_03

## Summary
1 violation(s) found by the deterministic checks.

## Violations Found
1. **STATUS_CODE_MISMATCH** on `DELETE /orders/{order_id}` (confidence: HIGH)

## Details
### STATUS_CODE_MISMATCH: DELETE /orders/{order_id}
- Spec: Success response status is [204].
- Code: Handler declares status 200.
- Evidence: Spec responses=['204'], declared_status_code=200.

## Recommendation
Fix the code or update the spec for each finding above, then rerun the validator. Treat MEDIUM confidence findings as review prompts, not proof, because static analysis cannot see runtime behavior.
