# API Contract Validation Report: case_10

## Summary
1 violation(s) found by the deterministic checks.

## Violations Found
1. **TYPE_MISMATCH** on `GET /users/{user_id}/permissions` (confidence: MEDIUM)

## Details
### TYPE_MISMATCH: GET /users/{user_id}/permissions
- Spec: Field 'permissions.resources[].access_level' has type integer.
- Code: Code returns a str value for 'access_level'.
- Evidence: Spec type=integer, returned literal/enum type=str.

## Recommendation
Fix the code or update the spec for each finding above, then rerun the validator. Treat MEDIUM confidence findings as review prompts, not proof, because static analysis cannot see runtime behavior.
