"""Lossless projection of source-provided Lean tactic traces (no inference)."""

from __future__ import annotations


def trace_fields(steps: list[dict]) -> dict:
    """Keep ordered tactics, state pairs, premise occurrences and original steps.

    Missing annotations mean unknown, not an empty dependency set. Premise
    occurrences carry the zero-based step index and the original descriptor.
    """
    if not isinstance(steps, list) or any(not isinstance(s, dict) for s in steps):
        raise ValueError("expected a list of trace objects")
    tactics, states, premises = [], [], []
    has_annotations = False
    for index, step in enumerate(steps):
        tactic = step.get("tactic")
        if not isinstance(tactic, str):
            raise ValueError("trace tactic must be a string")
        tactics.append(tactic)
        before, after = step.get("state_before"), step.get("state_after")
        if any(v is not None and not isinstance(v, str) for v in (before, after)):
            raise ValueError("proof states must be strings or null")
        states.append({"step_index": index, "before": before, "after": after})
        annotation = step.get("annotated_tactic")
        if annotation is None:
            continue
        if (not isinstance(annotation, (list, tuple)) or len(annotation) != 2
                or not isinstance(annotation[0], str) or not isinstance(annotation[1], list)):
            raise ValueError("invalid annotated_tactic")
        has_annotations = True
        for premise in annotation[1]:
            if not isinstance(premise, dict):
                raise ValueError("premise annotation must be an object")
            premises.append({"step_index": index, "premise": premise})
    return {"tactics": tactics, "proof_states": states,
            "premises": premises if has_annotations else None,
            "proof_steps": steps}
