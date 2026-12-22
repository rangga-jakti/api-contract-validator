# API Contract Validation Report: case_05

## Summary
1 violation(s) found by the deterministic checks.

## Violations Found
1. **RESPONSE_FIELD_RENAME** on `POST /auth/login` (confidence: MEDIUM)

## Details
### RESPONSE_FIELD_RENAME: POST /auth/login
- Spec: Response field 'token' is documented.
- Code: No returned dict in the module has key 'token'.
- Evidence: Observed return keys include ['access_token', 'expires_in', 'issued_at'].

## Recommendation
Fix the code or update the spec for each finding above, then rerun the validator. Treat MEDIUM confidence findings as review prompts, not proof, because static analysis cannot see runtime behavior.
