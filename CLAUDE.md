# Motorq prototype — rules for this repo
- 3-hour prototype for a fleet-operations decision. Simple beats clever.
- Python + Streamlit. Business math lives ONLY in pure functions in rebalance/economics.py (type hints, docstrings).
- No LLM call may produce or change a number. The recommendation agent may only choose one engine-scored option id or `escalate`, using read-only tools. Every number it writes must appear in a tool result it received this session, with the same sign; otherwise show the engine's pick.
- Pydantic models validate inputs; show friendly errors, never stack traces.
- pytest test for every economics function, including edge cases (zero, negative, infeasible, ties).
- Always TDD, red-green-refactor: write a failing test first and run it to see it fail (red), write the minimum code to pass (green), then refactor with tests green. No production code without a failing test that demanded it; this applies to bug fixes too (reproduce with a failing test first).
- No database, auth, Docker, or React unless I ask.
- Before writing code: propose file layout and function signatures, then wait for my OK.
- Commit after each working milestone with a clear message.
