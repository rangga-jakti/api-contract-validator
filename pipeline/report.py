"""Deterministic markdown report writer. No network, no API key."""


def render_report(case_id: str, violations: list, method: str = "deterministic") -> str:
    lines = [f"# API Contract Validation Report: {case_id}", ""]
    lines.append("## Summary")
    if not violations:
        lines.append(
            f"No contract drift found by the {method} checks. "
            "Spec and code agree on every rule that could be checked statically."
        )
    else:
        lines.append(
            f"{len(violations)} violation(s) found by the {method} checks."
        )
    lines.append("")
    lines.append("## Violations Found")
    if not violations:
        lines.append("None.")
    else:
        for index, violation in enumerate(violations, start=1):
            lines.append(
                f"{index}. **{violation['type']}** on `{violation['endpoint']}` "
                f"(confidence: {violation.get('confidence', 'MEDIUM')})"
            )
    lines.append("")
    lines.append("## Details")
    if not violations:
        lines.append("Nothing to fix.")
    else:
        for violation in violations:
            lines.append(f"### {violation['type']}: {violation['endpoint']}")
            lines.append(f"- Spec: {violation['spec_says']}")
            lines.append(f"- Code: {violation['code_does']}")
            lines.append(f"- Evidence: {violation['evidence']}")
            lines.append("")
    lines.append("## Recommendation")
    if not violations:
        lines.append("Keep the spec and code in sync as the service changes.")
    else:
        lines.append(
            "Fix the code or update the spec for each finding above, then rerun "
            "the validator. Treat MEDIUM confidence findings as review prompts, "
            "not proof, because static analysis cannot see runtime behavior."
        )
    lines.append("")
    return "\n".join(lines)
