# Scenario 1 offline acceptance

Use the fictional dataset in `sample_data/` and run `uv run pytest` from the repository root.

- Three products have material-cost changes of MYR +3.0000, −1.0000 and +3.0000.
- The product view shows movements in both directions. The component view shows supplier wording, workbook, sheet and row.
- The [five known-answer cases](../submission/unseen_questions.json) cover multiple suppliers, vague and pending reasons, untrusted wording and a decrease.
- The provider receives only approved theme codes and local references. The validator rejects invented, omitted or duplicate codes and free-form explanations.
- Formula workbooks, malformed inputs and oversized inputs are rejected. Procurement can review the remaining issues in the data-quality view.
- Use the [installer checklist](../installer/README.md) for desktop and clean-machine acceptance.
