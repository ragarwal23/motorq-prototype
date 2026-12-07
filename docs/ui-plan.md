# Plan: Screen + AI summaries (phase 2)

## 1. Status
- v2, 2026-12-07 10:46 CT. Supersedes ui-plan v1, which was the short version from earlier.
- Builds on phase 1 (`docs/plan.md`): the `rebalance/` engine is done, all 20 tests pass, and `scripts/print_plan.py` prints 5 actions worth +$4,520.
- Deadline 12:55. Step 1 starts only after the user replies "go".

## 2. Why & goal
Three teams judge rebalancing with different yardsticks. The engine gives one shared unit (net value). The screen has to
**show** the plan and let each team **ask about it in their own terms**.

**Use case:** the HQ planner opens the app and hovers over the Dallas → Austin arc. The tooltip reads "Drop-off fee, ~9 trucks, +$2,086
(range $1,772–$2,086)". They click it, choose "Branch manager", and get 3 sentences on what it means for Dallas's scorecard. Every number in those sentences comes from the engine.

**Covers:** `app.py` (UI), `rebalance/explain.py` (AI summaries), and their tests. **Doesn't cover:** any change to the math.

## 3. Definition of Done

### Acceptance criteria (exit 0 = pass)
1. `.venv/bin/python -m pytest -q`: all tests pass, the 20 existing ones plus the new ones.
2. `.venv/bin/python -m pytest tests/test_app.py -q`: the app renders with no exception and **no `ANTHROPIC_API_KEY`**.
3. `.venv/bin/python -m pytest tests/test_explain.py -q`: text containing any number missing from the facts is replaced by the template.
4. `.venv/bin/python -m pytest tests/test_app.py::test_invalid_settings_show_friendly_error -q`: bad slider input shows an `st.error`, not an exception.
5. Manual (user): `.venv/bin/streamlit run app.py`. Hover shows tooltips, clicking a table row or map item fills the panel, and switching audience changes the text.

### Budgets (exceeding any = stop and ask)
| Budget | Max |
|---|---|
| New files | 4 (§4) |
| LOC per new file | `app.py` 250 · `explain.py` 120 · each test file 120 |
| New DB tables / columns | 0 / 0 |
| New metric / event names | 0 |
| New dependencies | 0 (streamlit 1.68, pydeck 0.9.3, altair 6.3, pandas, anthropic, python-dotenv are already installed) |
| LLM calls per click | at most 1, cached per (facts, audience) |
| Changes to `rebalance/economics.py`, `models.py`, `data.py` | 0 lines |

### Must-handle edge cases
- **No API key, an API error or timeout, or an ungrounded number** → template text labeled "Template". The app never crashes.
- **Nothing clicked yet** → the panel summarizes the whole plan.
- **Plan has no actions** (e.g., every margin is 0) → "Nothing to fix today". Tables stay empty and nothing errors.
- **Invalid settings** (Pydantic `ValidationError`) → friendly `st.error` with the field name. The rest of the page stops cleanly with `st.stop()`.
- **Infeasible options** appear in the options tab with their reason (`note`), never as a recommendation.
- **Dollar signs** in any text are escaped, because `st.markdown` treats `$…$` as math.

### Out of scope
- **Not building:** video, deploy, NOTE.md, README, login, saving state between visits, multi-page app, data upload.
- **Forbidden by name:** no math in `app.py` or `explain.py` (formatting and summing engine outputs for display only); no LangGraph,
  Agent SDK or agent loop; no custom JS/CSS components; no `st.experimental_*`; no new config file; no prompt rule about
  which method is better (that's code's job); no new dependency; no edits to `rebalance/economics.py`, `models.py` or `data.py`.

## 4. File inventory (closed)
| Path | Action | Why |
|---|---|---|
| `app.py` | CREATE | Streamlit entry point. Streamlit runs it from the repo root. |
| `rebalance/explain.py` | CREATE | facts, prompt, one LLM call, number check, template |
| `tests/test_explain.py` | CREATE | acceptance #3 |
| `tests/test_app.py` | CREATE | acceptance #2, #4 |

Read first: `rebalance/models.py:59-128` (Settings, Option, Plan, BranchImpact fields), `rebalance/economics.py` (`plan_greedy`, `branch_impact`, `rank`),
`rebalance/data.py` (`make_network`, branch lat/lon), `scripts/check_llm.py` (the working Anthropic call, model `claude-haiku-5-5`).

## 5. Closed decisions (do not re-litigate)
1. **Hover = deterministic tooltips; click = AI summary.** *Why:* Streamlit has no hover events, but it has `on_select`.
2. **The model is one narrow node in a fixed workflow:** click → `build_facts` (code) → one LLM call → `numbers_grounded` (code) → show it or the template.
   *Why not an agent:* the next step is always known, and there are no tools to call.
3. **The model sees only a flat dict of pre-formatted strings.** *Why:* it can copy "$2,086" but can't do arithmetic it was never asked to do.
4. **Templates first (step 1), AI second (step 2).** *Why:* a working screen exists even if the AI step slips.
5. **One `app.py`, no `pages/`, no UI helper module.** *Why:* 250 lines is readable; splitting it is YAGNI.
6. **Selections go through `on_select` callbacks** that write `st.session_state["selected"] = (kind, id)`. *Why:* several widgets can be clicked, and the last click wins.
7. **The engine reruns on every slider change, with no caching.** *Why:* it's fast. Only `make_network` and the LLM call are cached (`st.cache_data`).

## 6. Architecture
```
sidebar sliders ──► Settings (Pydantic) ──► plan_greedy(make_network(seed), settings) ──► Plan, branch_impact()
                         │ ValidationError → st.error + st.stop()
Plan ──► metrics · map (pydeck) · 4 tabs (st.dataframe / Altair)
click (table row / map item) ──► session_state["selected"] = (kind, id)
selected + audience ──► build_facts() ──► summarize() ──► panel text + badge ("AI ✓ numbers checked" | "Template")
```
**Screen:**
- **Sidebar:** seed; Planning (horizon, buffer); Profit per day (pickup, moving truck, box truck); Moving (drive $/mi, drive days, haul $/mi, haul days); Pricing (discount, drop-off fee, response, delay, range).
- **Top:** 4 `st.metric`: Net value vs doing nothing · Lost rental days before → after · Actions · Cost of actions.
- **Row:** map (2/3 width) and AI summary panel (1/3 width).
  - Map: `ScatterplotLayer` id `branches` (red = short in any class, blue = spare, grey = balanced) and `ArcLayer` id `actions` (color by method).
  - Tooltips show the branch's per-class on hand / demand / lost days, and each action's method / trucks / net / range.
- **Tabs:** Actions · Options per gap (best per gap ✅ by `rank`) · Branch scorecard · Truck counts (branch + class selectbox, Altair lines for before / after / demand, with tooltips).
  - Every table: `st.dataframe(on_select=callback, selection_mode="single-row", hide_index=True)`, with column `help=` text.

**Selected item kinds:** `("plan", None)` by default, `("action", i)`, `("option", "gap|i")`, `("branch", name)`.
**Schema / metrics:** none added (0/0/0 against the budget).

## 7. API surface (`rebalance/explain.py`)
```python
Audience = Literal["hq", "branch", "revenue"]
def money(x: float) -> str                      # "$2,086" / "-$16"; the ONLY number formatter (app uses it too)
def build_facts(kind: str, item: Option | BranchImpact | None, plan: Plan, settings: Settings) -> dict[str, str]
def numbers_in(text: str) -> list[float]        # finds numbers, strips $ , % and minus signs; returns abs values
def numbers_grounded(text: str, facts: dict[str, str]) -> bool   # every number in text appears in some fact value
def template_summary(audience: Audience, facts: dict[str, str]) -> str
def summarize(audience: Audience, facts: dict[str, str], client=None) -> tuple[str, Literal["ai", "template"]]
```
**Facts always include:** `horizon_days`, `plan_net_value`, `lost_days_before`, `lost_days_after`, `action_count`. Then, by kind:
- **action / option:** method (in plain words), route, class, trucks, cost, net value, low, high, receiver days, the best alternative's method and net.
- **branch:** trucks in/out, local change, donor credit, score with credit.

**Prompt:** a system message gives the audience's lens (below). The user message is `FACTS:` plus JSON.
Rules: use only the numbers in FACTS, copied exactly; 2–4 sentences; plain English; no advice beyond the facts.
- HQ: value to the network compared with doing nothing.
- Branch manager: what happens to this branch, and the credit.
- Revenue management: how pricing compared.

`max_tokens=250`. The client comes from `anthropic.Anthropic()` after `load_dotenv()`. If there's no key, skip the call.

### Code vs model split
| Output field | Where it comes from | Owner |
|---|---|---|
| Which item is summarized | click → `session_state["selected"]` | code |
| Audience | `st.radio` | code (user) |
| Every number (cost, days, net, range, credit, totals) | engine → `build_facts` via `money()` | code |
| Recommended method, best alternative | `plan_greedy` / `rank` | code |
| 2–4 sentence wording for the audience | LLM, given only the facts | model |
| Show the AI text or the template | `numbers_grounded` | code |

## 8. Migration plan
None (no data store).

## 9. Ordered steps (stop after each, explain in plain words, commit)
| Step | Build | Gate |
|---|---|---|
| 1 | `explain.py` with **only** `money`, `build_facts`, `numbers_in`, `numbers_grounded`, `template_summary`, and a `summarize` that always returns the template; `app.py` complete; `tests/test_app.py` | #2, #4, then the user runs it (#5 minus the AI text) |
| 2 | `summarize` makes the LLM call, with grounding and fallback, cached in `app.py`; `tests/test_explain.py` | #1, #3, #5 |
| 3 | Fresh-context review (`superpowers:code-reviewer` agent) against this plan → fix real issues | #1–#5 |

## 10. Tests
- `tests/test_app.py`
  - `test_app_runs_without_api_key` (#2): `monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)`, `AppTest.from_file("app.py").run(timeout=30)`, assert `not at.exception` and 4 metrics rendered.
  - `test_invalid_settings_show_friendly_error` (#4): set a sidebar input (e.g., buffer) to a value Pydantic rejects through `at.number_input`, or monkeypatch `Settings` to raise; assert `at.error` is non-empty and `not at.exception`.
  - `test_zero_margin_shows_nothing_to_fix` (edge case): set all margins to 0 and assert the "Nothing to fix today" text is shown.
- `tests/test_explain.py` (#3)
  - `test_money_formats_negative_and_commas`
  - `test_numbers_grounded_accepts_formatted_copies` ("$2,086" matches the fact "$2,086"; "2086" matches too)
  - `test_numbers_grounded_rejects_invented_number`
  - `test_template_is_grounded_for_every_audience_and_kind`
  - `test_summarize_without_client_uses_template`
  - `test_summarize_falls_back_when_model_invents_a_number` (a fake client returns "saves $9,999")
  - `test_summarize_returns_ai_when_grounded` (a fake client echoes fact numbers)
  - `test_summarize_falls_back_on_client_exception`
- A **fake client** is a tiny class with `.messages.create(**kw)` returning an object with `.content[0].text`. No network calls in tests.

## 11. Footguns
- Escape `$` as `\$` before `st.markdown`, or render with `st.text` / `st.caption`.
- `st.dataframe` selections are **row positions**, so use `.iloc` on the same DataFrame that was displayed.
- pydeck selection shape: `event.selection["objects"]["<layer id>"]` is a list of the data rows. Print it once to confirm. If clicking is still unreliable after 10 minutes, keep the map hover-only (tables still click).
- AppTest can't click a pydeck map or a dataframe row, so the click flow is checked manually (#5).
- Widget keys must be unique and stable, or selections reset on rerun.
- `st.cache_data` hashes its arguments, so pass the facts as a JSON string, not a dict containing models.
- Grounding: the small integers in the template wording (e.g., "2–4") must not appear in model text. Facts include `horizon_days` so "7-day" passes.
- Run Python only via `.venv/bin/…`. Never read or print `.env`.

## 12. Open questions
All closed.

## Execution discipline
Read the whole plan first. Re-read §3 Budgets and §4 before each step. If a budget is hit or a file outside §4 is needed, stop and ask.
After each step, explain what was built in plain words, commit, and wait for "ok".
