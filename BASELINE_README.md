# NEXORA Computing | HRIS & People Analytics
100% synthetic portfolio data. Do not replace with actual employee data in a public repository.

## Run
Python 3.10+ (standard library only).
1. Extract ZIP.
2. In VS Code terminal, run `python build_snapshot.py` (Windows: `py build_snapshot.py` also works).
3. `output/snapshot.json` and `output/verify.json` are generated.
4. Use `IMPLEMENTATION_PROMPT.md` with the existing analytics site's source in a separate repository.
The starter is a calculation and verification engine, not a deployed HRIS or complete UI.

## Data model
Employee ID is immutable, all employees including terminated retained. `employees.current_org_id` is last primary organization for terminated employees. Active on d means hire_date <= d < exit_date, with blank exit_date open-ended. Assignment and compensation intervals use [valid_from, valid_to). Use one primary assignment per active employee; concurrent assignment is for leadership, excluded from distinct HC. Organizational leadership is separate from team assignments. Organizations currently model new unit creation, not historical renaming/closure; extend with versioned organization history before real rollout. Reporting-line history beyond modeled org leadership and individual promotions is not fully modeled. Education and career tables allow multiple rows per employee. Work country is static in this sample. Leave remains in contractual headcount. Emergency contact values are deliberately invalid test tokens. Visa validity and stock vesting are simplified fictional records, not legal/contractual models.
`requisitions` includes historical closed one-seat reqs and 41 currently approved 2027 Q1 slots. 7 accepted, 6 offer, 15 interview, 13 sourcing. 4 planned departures; no unexpected future attrition modeled. Conversion probabilities are assumptions, not estimates. Accepted hires are not yet employed; actual fill rate 0%. PBB is target, not paid amount. Stock grant sizes are not valuations. USD/KRW 1400 is fictional and fixed. Historical pay rows model base run-rate, not cash payroll. No causal experiments, performance or actual payroll data provided.
Data cutoff 2026-12-12; 2025 120 HC added as assumed milestone. Current December is partial. Quality fixture describes mutations; tests are not yet executed against mutated copies. Clean baseline 10 rules passed, Python vs SQLite 63 checks matched. Independent SQL only verifies HC, current base run-rate, current approved TO, not every metric. Actual browser UI and authorization not yet tested.
