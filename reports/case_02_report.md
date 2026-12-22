# API Contract Validation Report: case_02

## Summary
1 violation(s) found by the deterministic checks.

## Violations Found
1. **RESPONSE_FIELD_RENAME** on `GET /products` (confidence: MEDIUM)

## Details
### RESPONSE_FIELD_RENAME: GET /products
- Spec: Response field 'price' is documented.
- Code: No returned dict in the module has key 'price'.
- Evidence: Observed return keys include ['base_price', 'cat', 'category', 'cost', 'display_name', 'id', 'name', 'product_id'].

## Recommendation
Fix the code or update the spec for each finding above, then rerun the validator. Treat MEDIUM confidence findings as review prompts, not proof, because static analysis cannot see runtime behavior.
