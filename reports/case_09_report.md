# API Contract Validation Report: case_09

## Summary
1 violation(s) found by the deterministic checks.

## Violations Found
1. **SECURITY_MISSING** on `POST /webhooks` (confidence: HIGH)

## Details
### SECURITY_MISSING: POST /webhooks
- Spec: Header 'X-Webhook-Secret' is required.
- Code: Handler receive_webhook accepts no matching header parameter.
- Evidence: Spec header_params=['X-Webhook-Secret'], code header_params=[].

## Recommendation
Fix the code or update the spec for each finding above, then rerun the validator. Treat MEDIUM confidence findings as review prompts, not proof, because static analysis cannot see runtime behavior.
