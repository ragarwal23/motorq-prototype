# Motorq prototype — rules for this repo
- 3-hour prototype for a fleet-operations decision. Simple beats clever.
- Python + Streamlit. Business math lives ONLY in pure functions in rebalance/economics.py (type hints, docstrings).
- No LLM call may produce or change a number. The LLM only explains a results dict; verify every number it outputs appears in that dict, else use a template sentence.
- Pydantic models validate inputs; show friendly errors, never stack traces.
- pytest test for every economics function, including edge cases (zero, negative, infeasible, ties).
- Always TDD, red-green-refactor: write a failing test first and run it to see it fail (red), write the minimum code to pass (green), then refactor with tests green. No production code without a failing test that demanded it; this applies to bug fixes too (reproduce with a failing test first).
- No database, auth, Docker, or React unless I ask.
- Before writing code: propose file layout and function signatures, then wait for my OK.
- Commit after each working milestone with a clear message.
