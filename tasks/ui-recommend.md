# Plan: UI for the AI recommendation (simple, smooth, impressive)

## 1. Status
- **v1, 2026-12-07.** Sub-plan of [tasks/ai-recommend.md](ai-recommend.md).
- **Supersedes** in ai-recommend.md: the Phase B UI bullet (§6, "UI: flags and who signs off columns"), §7 "UI", step 9's `app.py` part and step 13.
- **Amends** ai-recommend.md:
  - §3 budget: new files 3 → 4, adding `rebalance/ui_card.py`
  - §3 ban: "no new module besides `rebalance/agent.py`" becomes "besides `agent.py` and `ui_card.py`"
  - §7 API: `recommend(...)` gains `on_step: Callable[[str, dict], None] | None = None`
- **Runs inside the parent plan's phases**, never before them:
  - **U1** runs as step 9 (Phase B), after `stakeholder_ledger` and `realism_flags` exist.
  - **U2–U4** run as step 13 (Phase C), after `rebalance/agent.py` passes C1.

## 2. Why & goal
**The bet.** The planner should trust an AI pick in under 10 seconds of reading. The screen has to make three things obvious: what the engine says, whether the AI agrees, and who pays. It also has to feel alive while the agent is working, not frozen.

**What this plan covers:**
1. The decisions table gets `flags` and `signs off` columns, plus the caption "values if done alone".
2. A new section **4 · Recommendation**, which shows the engine pick instantly with no LLM call.
3. The Recommend flow: a context note, live progress showing which data the AI is checking, then an **Engine pick | AI pick** pair of cards, the stakeholder ledger, the AI's reasoning and evidence.
4. **Auto-select:** when the AI picks an option, the decisions table marks it 🤖 and the math panel (section 3) switches to that option.

**Use case.** The planner clicks "Austin · moving truck". Section 4 already shows the engine pick card: "Driver transfer · Dallas → Austin", its net value and its ledger. They type "Dallas has a convention Fri–Sun" and press **Ask AI**.
- A status box ticks through "Checking Dallas branch…" and "Opening Driver transfer · San Antonio → Austin…".
- It collapses to "AI checked 2 things · 9 s".
- The right card reads "AI pick: Driver transfer · San Antonio → Austin" with an orange "Differs from engine" badge, and the quote "Based on your note: “Dallas has a convention Fri–Sun”".
- Section 3 now shows the San Antonio transfer's math, and its row in the decisions table has 🤖.

## 3. Definition of Done

### Acceptance criteria (`exit 0` is the only pass signal)
| # | Stage | Command |
|---|---|---|
| U1 | U1 | `.venv/bin/python -m pytest -q tests/test_app.py -k "flags or signoff or done_alone"` |
| U2 | U2 | `.venv/bin/python -m pytest -q tests/test_app.py -k "engine_card or ledger_rows or headline"` |
| U3 | U3 | `.venv/bin/python -m pytest -q tests/test_app.py tests/test_agent.py -k "recommend or step or cached or no_explain"` |
| U4 | U4 | `.venv/bin/python -m pytest -q tests/test_app.py -k "focus"` |
| U5 | all | `test $(wc -l < app.py) -le 240 && test $(wc -l < rebalance/ui_card.py) -le 130` |
| U6 | all | `! grep -nE 'unsafe_allow_html|"Explain|st\.html|components\.' app.py rebalance/ui_card.py` (no custom HTML or CSS; the Explain button is gone) |
| U7 | all | `.venv/bin/python -m pytest -q` (full suite green, no network) |

**Manual, not gated:** launch the app with the `launch-motorq` skill. Take screenshots of section 4 before Ask AI, after a no-key fallback, and, if the user OKs the API cost, after one live run. Report what you see; this check never decides pass or fail.

### Budgets (going over one = stop and ask)
| Budget | Max |
|---|---|
| New files | 1: `rebalance/ui_card.py` |
| LOC `rebalance/ui_card.py` | 130 |
| LOC `app.py` | 240 (today 220; moving the label helpers out frees about 25) |
| New test files | 0 (UI tests go in `tests/test_app.py`; one `on_step` test goes in `tests/test_agent.py`) |
| New `st.session_state` keys | 3: `recs`, `focus`, `focus_rows` |
| Custom CSS / HTML / JS | 0 |
| New dependencies | 0 (Streamlit 1.68.0 has `st.status`, `st.badge`, `st.form` and `st.container(border=True)`) |
| LLM calls per page load or row click | 0 (only on Ask AI, and never for a cached key) |
| New Settings fields / DB tables / metric names | 0 / 0 / 0 |

### Must-handle edge cases
- **No API key:** the right card shows "AI unavailable · showing engine pick" plus the reason. No exception.
- **Fallbacks** (refusal, deadline, bad output): same card as no key, with `fallback_reason`. Not cached, so pressing again retries.
- **AI agrees with the engine:** one green "✓ AI agrees" badge. The right card holds only why and evidence, not a duplicate headline and ledger.
- **AI picks an option that isn't in `best_per_method`** (same method, different donor): add it as an extra row in the decisions table, marked 🤖.
- **`escalate`:** the right card reads "Escalate: needs a human decision" with evidence. Nothing is auto-selected.
- **The engine pick is `nothing`:** the left card reads "No action", with an all-dash ledger and no sign-offs.
- **The user clicks a different decision row after an AI pick:** focus clears and section 3 follows the click.
- **The user changes the shortage, seed, a setting or the note:** that is a new cache key, so section 4 shows a fresh engine card and no stale AI card.
- **An empty note:** allowed; it is sent as "none given".
- **No shortages** (`gaps == []`): section 4 is not rendered.

### Out of scope
- **Not building:**
  - streaming the AI's tokens
  - a chat or follow-up questions
  - a recommendation history across shortages
  - export or share
  - a whole-plan recommendation
  - flags/sign-offs in the "All options" expander or the "Full plan" tab (decision UD5)
  - restyling sections 1–3 beyond the two new columns and the 🤖 marker
- **Forbidden by name:**
  - no `unsafe_allow_html`, custom CSS, components or JS
  - no `st.chat_message` or `st.chat_input`
  - no `st.fragment` (UD6)
  - no new page, tab or sidebar control
  - no animation library or `time.sleep` for effect
  - no number rendered from model text: every figure in section 4 comes from `Option` or `Ledger`
  - no second agent call to "summarize" or "polish" the AI text

## 4. File inventory (closed; touching any other file = stop and ask)
| Path | Action | Why this file owns it |
|---|---|---|
| `rebalance/ui_card.py` | CREATE | Labels moved from `app.py` (`METHOD`, `label`, `action_label`, `signed`); pure row/label builders; `render_recommendation(...)`. |
| `app.py` | UPDATE | Import the labels; add the 2 columns and the caption; add section 4; focus override for section 3; delete the Explain radio, `cached_summary` and the `build_facts` import. |
| `rebalance/agent.py` | UPDATE | Add the `on_step` callback to `recommend` (one line per tool call). |
| `tests/test_app.py` | UPDATE | U1–U4 tests; replace `test_no_llm_call_without_explain_click`. |
| `tests/test_agent.py` | UPDATE | `test_on_step_called_once_per_tool_call`. |
| `tasks/ai-recommend.md` | UPDATE | Apply the §1 amendments; point steps 9 and 13 here. |
| `tasks/ui-recommend.md` | UPDATE | Tick off steps. |

**Read first:**
- [app.py:20-77](../app.py#L20-L77): labels and table helpers that move or change
- [app.py:162-204](../app.py#L162-L204): sections 2 and 3, and the Explain block being deleted
- [tests/test_app.py](../tests/test_app.py): AppTest conventions; the `no_api_key` fixture
- [tasks/ai-recommend.md](ai-recommend.md) §6 Phase B/C and §7: `Ledger`, `Recommendation`, option ids, `recommend`
- `rebalance/agent.py` and the `Ledger` model as built in Phase B/C. **Use their actual field names.** This plan uses the §6 names: `receiver_value`, `donor_value`, `other_value`, `rm_cash`, `ops_cost`, `hq_net`, `signoffs`.

## 5. Closed decisions (do not re-litigate)
| # | Decision | Why this, not X |
|---|---|---|
| UD1 | **Section 4 sits below section 3.** Sections 1→2→3 stay as they are. | User's choice. The flow reads "see, pick, check the math, ask the AI". |
| UD2 | **The engine card renders before any click**, with code only. The button is labelled **Ask AI** and sits below the note. | The section is never empty, and the page stays instant (0 LLM calls on load). "Ask AI" says what will happen. |
| UD3 | **The note and button live in an `st.form`.** | Typing doesn't rerun the page; one submit means one rerun. This is the smoothness win at no cost. |
| UD4 | **Live progress via `st.status`**, fed by `recommend(on_step=...)`. Each tool call writes one code-built line from `step_label(name, args)`. On finish: `status.update(label="AI checked {n} things · {s} s", state="complete", expanded=False)`; on fallback `state="error"`. | It shows the agent working through real data, which is the impressive part, with no streaming and no model text in the labels. |
| UD5 | **Flags and sign-offs appear only in the decisions table and the cards.** In the table they are `st.column_config.ListColumn`. | `realism_flags` re-simulates, so 6 rows are fine and 50+ in the expander is slow. The card is where the decision is made. |
| UD6 | **No `st.fragment`.** After a result, the code calls `st.rerun()` so section 3 and the table pick up the focus. | Auto-select needs a full-app rerun anyway, and a fragment would add a second rerun path to test. |
| UD7 | **Auto-select via an override, not by setting the table's selection.** `focus[key] = option_id` and `focus_rows[key] = <rows at the time>`. On each run, if the table's current `selection.rows != focus_rows[key]` the user clicked, so delete `focus[key]`. Section 3 shows the focused option if there is one, otherwise the clicked row. | Streamlit's documented API has no way to set a dataframe's selected rows. The override is about 8 lines and testable. |
| UD8 | **The AI row's marker is a 🤖 in a new `AI` column**, tinted light blue (`#e3eefa`) via the existing `highlight` Styler. When AI and ★ are the same row, it stays green. | It uses the same Styler mechanism already there, so no new CSS. |
| UD9 | **Card layout:** `st.columns(2)`, each column an `st.container(border=True)`. <br>• **Left, "Engine pick":** headline, `st.metric("Net value if done alone", signed(net), delta=None)`, a range caption. <br>• **Right, "AI pick":** a badge (`st.badge`: green "✓ AI agrees", orange "Differs from engine", grey "Escalate", red "AI unavailable"), a headline if different, then `why`. <br>• **Under both:** the ledger for the AI pick (or the engine pick if they agree or it fell back) as an `st.dataframe` with rows HQ / {receiver} branch / {donor} branch / Revenue mgmt / Fleet ops and columns `value`, `effect` (gains, loses or —), `signs off` (✍️ or empty). <br>• Then evidence as `st.info("Based on your note: “…”")` or `st.info("Based on flag: …")`, assumption conflicts as `st.warning`, concerns as a bullet list, and the expander "Data the AI checked". | Native components only: they look polished, need zero CSS, and are covered by AppTest. |
| UD10 | **Cache per D15** (`st.session_state["recs"]`, key `(seed, gap key, note, settings.model_dump_json())`). Only `source == "ai"` results are stored. A cache hit renders instantly with the status line "From this session". | Same as the parent plan; a cached result never fakes the progress box. |
| UD11 | **The app calls `agent.recommend` through the module** (`from rebalance import agent`, then `agent.recommend(...)`). | Tests monkeypatch `rebalance.agent.recommend`, same pattern as today's `summarize`. |

## 6. Architecture

### UI ownership: every element and where it comes from
| UI element | Source | Owner |
|---|---|---|
| Engine headline | `action_label(opt)` + `" · " + " → ".join(trip_route(opt))` | code |
| Net value metric, range | `Option.net_value`, `low`, `high` | code |
| Ledger rows | `stakeholder_ledger(opt, settings)` | code |
| `flags` column | `realism_flags(opt, settings, net)` | code |
| `signs off` column | `Ledger.signoffs` mapped to labels | code |
| Badge | compare `rec.option_id` with the engine id, `rec.source` | code |
| AI headline | label of the option with `id == rec.option_id` | code |
| Progress lines | `step_label(tool_name, args)` | code |
| `why`, `concerns` | `Recommendation` text (D2-checked, number-free) | model |
| Evidence quote | `Recommendation.evidence` (D14-checked) | model |
| Assumption conflicts | `Recommendation.assumption_conflicts` | model |
| "Data the AI checked" | `Recommendation.tool_calls` | code |
| 🤖 marker, section 3 focus | `focus[key]` | code |

### `rebalance/ui_card.py` (≤ 130 LOC; type hints and docstrings)
```python
METHOD: dict[str, str]                        # moved from app.py
def label(method: str) -> str                 # moved
def action_label(option: Option) -> str       # moved
def signed(value: float) -> str               # moved
def option_id(option: Option) -> str          # f"{method}:{donor}>{receiver}"; must match agent.py, so import from it if agent exposes one
def headline(option: Option) -> str           # "Driver transfer · San Antonio → Austin"; "No action" for nothing
def ledger_rows(ledger: Ledger, option: Option) -> list[dict]   # 5 rows: who / value / effect / signs off
def step_label(name: str, args: dict) -> str
    # option_detail → "Opening {headline of id}…"  (falls back to the raw id if unknown)
    # branch_state  → "Checking {branch} branch…"
    # lane_traffic  → "Checking traffic {origin} → {dest}…"
    # anything else → "Checking data…"
def badge(rec: Recommendation | None, engine_id: str) -> tuple[str, str]  # (text, color); None → ("", "")
def render_recommendation(gap: Shortage, options: list[Option], engine: Option,
                          rec: Recommendation | None, settings: Settings) -> None   # Streamlit drawing only
```
`ledger_rows`, `headline`, `step_label` and `badge` are pure, and tested directly. `render_recommendation` is tested through AppTest.

### `app.py` section 4 flow
```
gap, key, options = ...                              # existing
engine = gap.recommended
focus  = session_state.focus.get(key)                # UD7
if focus and event.selection.rows != focus_rows[key]: drop focus
shown  = options + [ai option if focus and it is not in options]   # edge case
choice = option(focus) if focus else shown[picked(...)]
... section 3 renders `choice` (unchanged code) ...
st.subheader("4 · Recommendation")
rec = session_state.recs.get(cache_key)
with st.form(f"f_{key}"):  note = text_area(...); go = form_submit_button("Ask AI", type="primary")
if go and rec is None:
    with st.status("Asking the AI…", expanded=True) as box:
        rec = agent.recommend(key, note, net, settings, plan, on_step=box.write)
        box.update(label=..., state="complete" if rec.source == "ai" else "error", expanded=False)
    if rec.source == "ai": recs[cache_key] = rec;  focus[key] = rec.option_id unless escalate; focus_rows[key] = rows; st.rerun()
render_recommendation(gap, shown, engine, rec, settings)
```
A fallback `rec` is not stored. It is rendered in that same run, and the next rerun shows only the engine card. That is acceptable: pressing again retries.

### `agent.py` change
`recommend(..., on_step: Callable[[str, dict], None] | None = None)`. Before executing each tool call, `agent.py` calls `on_step(name, args)`. `app.py` wraps it as `lambda n, a: box.write(step_label(n, a))`, so the agent stays free of UI code and labels live only in `ui_card`.

## 7. API surface
- `recommend(gap_key, note, network, settings, plan, client=None, clock=time.monotonic, on_step=None) -> Recommendation`. `on_step(name: str, args: dict)` is called once per executed tool call, never for `submit_recommendation`, and exceptions from it propagate (it is our own code).
- No other new routes or contracts.

## 8. Migration plan
None: no storage. `session_state` keys are created with `setdefault`. To roll back, revert the stage commit.

## 9. Ordered steps (TDD: failing test, run it red, minimum code, refactor green)
Before each stage, re-read §3 Budgets and §4 File inventory.

**U1 (parent step 9, Phase B)**
1. Create `ui_card.py` by moving `METHOD`, `label`, `action_label` and `signed` from `app.py` (a refactor with the suite green first).
2. Red: `test_decision_table_has_flags_and_signoffs` and `test_values_if_done_alone_caption`. Green: `option_rows(..., settings, net)` adds `flags` and `signs off` for the decisions table only (UD5); add `column_config` with `ListColumn`; caption "Values if done alone. ★ = engine pick. Click one to see its math."
3. Run U1, U5, U7. Commit as part of the parent's Phase B commit.

**U2: engine card (parent step 13)**
4. Red: `test_headline_*`, `test_ledger_rows_five_stakeholders`, `test_ledger_rows_nothing_all_dashes`, `test_badge_states`. Green: the pure helpers.
5. Red: `test_engine_card_shows_before_any_click`, which asserts the subheader "4 · Recommendation", a metric labelled "Net value if done alone", a 5-row ledger dataframe and 0 agent calls. Green: `render_recommendation` with `rec=None`, wired into `app.py`. Delete the Explain radio, `cached_summary`, the `build_facts` import and `test_no_llm_call_without_explain_click`, replacing it with `test_no_explain_radio`.

**U3: Ask AI**
6. Red, in `test_agent.py`: `test_on_step_called_once_per_tool_call`. Green: the callback in `agent.py`.
7. Red, in `test_app.py`, each with a fake `recommend` patched on `rebalance.agent`: `test_recommend_without_key_shows_engine_pick` (uses the real `recommend`; the key is ""), `test_recommend_agree_shows_badge`, `test_recommend_deviation_shows_both_cards_and_evidence`, `test_recommend_escalate_card`, `test_recommend_step_labels_in_status`, `test_ai_result_cached_per_note`, `test_fallback_not_cached`. Green: form, status, cache and render branches.

**U4: auto-select**
8. Red: `test_focus_switches_math_to_ai_pick`, `test_focus_adds_missing_ai_row`, `test_focus_cleared_by_row_click`, `test_focus_not_set_on_escalate`. Green: UD7 override + UD8 marker.
9. Run U1–U7. Ask the user before a live API run. Launch the app (`launch-motorq` skill), screenshot section 4 before and after, and report. Commit with the parent's Phase C commit, or separately as "Recommendation card with live AI progress and auto-select" if the parent commit has already landed.

## 10. Tests
Conventions: plain functions; `AppTest.from_file(APP).run(timeout=30)`; the `no_api_key` autouse fixture; patch module attributes with `monkeypatch.setattr(agent, "recommend", fake)`. Fakes call `on_step("branch_state", {"branch": "Dallas"})` to exercise the status box. The fake's `option_id` comes from `plan.gap_options` of the first shortage, so the fake never invents ids.

| Test | File | Criterion |
|---|---|---|
| `test_decision_table_has_flags_and_signoffs` / `test_values_if_done_alone_caption` | app | U1 |
| `test_headline_move_and_nothing` / `test_ledger_rows_five_stakeholders` / `test_ledger_rows_nothing_all_dashes` / `test_badge_states` | app (imports `ui_card`) | U2 |
| `test_engine_card_shows_before_any_click` / `test_no_explain_radio` | app | U2, U3 |
| `test_on_step_called_once_per_tool_call` | agent | U3 |
| `test_recommend_without_key_shows_engine_pick` / `_agree_shows_badge` / `_deviation_shows_both_cards_and_evidence` / `_escalate_card` / `_step_labels_in_status` | app | U3 |
| `test_ai_result_cached_per_note` (second submit makes 0 calls; a changed note makes 1) / `test_fallback_not_cached` | app | U3, UD10 |
| `test_focus_switches_math_to_ai_pick` / `test_focus_adds_missing_ai_row` / `test_focus_cleared_by_row_click` / `test_focus_not_set_on_escalate` | app | U4 |

## 11. Edge cases / footguns
- **AppTest and `st.status`/`st.badge`:** if AppTest can't query an element type, assert on the text inside it (`at.markdown`, `at.caption`) rather than adding a test-only code path. If neither works, stop and ask.
- **Form submit in AppTest:** the submit button shows up in `at.button`; click it with `.click().run()`. Set the text area first with `at.text_area[0].input(note)`.
- **`st.rerun()` inside the submit branch:** the result must be written to `session_state` *before* the rerun, or it is lost.
- **Stale focus across shortages:** `focus` is keyed by gap key, so switching shortage never leaks a 🤖 into another table.
- **`focus_rows` comparison:** store `list(event.selection.rows)`. An empty list `[]` is a valid snapshot; don't treat it as "no snapshot".
- **Styler with two tints:** the order is ★ first (green), then 🤖 (blue). Test the colour only through the `AI` column value, not CSS.
- **LOC pressure on `app.py`:** if 240 is tight, move more rendering into `ui_card.render_recommendation`, never into a third module.
- **The engine pick from `gap.recommended` must equal `min(gap_options[key], key=rank)`** (parent D7). Don't recompute it in the UI.
- **The progress box must never show model text:** `step_label` only uses tool names and the arguments, which are ids or branch names validated by the tool.

## 12. Open questions
All closed. Field names of `Ledger` and `Recommendation` follow whatever Phase B/C actually built (§4 "Read first").
