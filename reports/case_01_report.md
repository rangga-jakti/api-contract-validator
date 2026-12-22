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

## Recommendation
Fix the code or update the spec for each finding above, then rerun the validator. Treat MEDIUM confidence findings as review prompts, not proof, because static analysis cannot see runtime behavior.
