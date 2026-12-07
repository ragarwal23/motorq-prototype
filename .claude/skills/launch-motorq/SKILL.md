---
name: launch-motorq
description: Launch the Motorq truck-rebalancing Streamlit app (app.py) locally and confirm it is serving. Use when the user says "launch Motorq", "run Motorq", "launch the UI", "run the app", "start streamlit", "open the app", or wants to see or check the screen.
---

# Launch Motorq

Starts `app.py` with the project's venv, waits until it answers, and gives the user the URL.

## Steps

1. **Pre-checks** (run from the repo root, `/Users/rachit/Documents/Motorq`):
   - `test -f app.py` fails → tell the user the screen isn't built yet (see `docs/ui-plan.md`). Stop here.
   - `.venv/bin/python -m pytest -q` fails → report the failing tests, then ask whether to launch anyway.
   - Port 8501 busy (`lsof -ti tcp:8501`) → if it's already this app, just give the URL; otherwise use port 8502.

2. **Start it in the background** (Bash with `run_in_background: true`):
   ```bash
   .venv/bin/streamlit run app.py --server.headless true --server.port 8501
   ```
   Use `.venv/bin/streamlit`, never a bare `streamlit` or `python3`: the shell's default Python is a different venv.

3. **Wait until it's up.** Use the health check, not a sleep:
   ```bash
   for i in $(seq 1 30); do curl -sf http://localhost:8501/_stcore/health && break; sleep 1; done
   ```
   It prints `ok` when the app is ready. If it never does, read the background output for the error and report it.

4. **Tell the user:**
   - The URL: `http://localhost:8501`
   - What to try: hover a map dot or arc to see its numbers; click a table row or map item to get the AI summary; switch the audience.
   - **AI summaries:** if `ANTHROPIC_API_KEY` isn't set, summaries show a "Template" badge. That's expected, and the app still works.

## To stop
```bash
kill $(lsof -ti tcp:8501)
```

## Rules
- Never read or print `.env`. The app loads the key itself through `python-dotenv`.
- Don't edit any code as part of launching. If the app shows an error, report it and ask before fixing anything.
