"""Confirm the API key in .env works with the agent's model. Run: .venv/bin/python scripts/check_llm.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv
import anthropic

from rebalance.agent import MODEL

load_dotenv()                      # reads ANTHROPIC_API_KEY from .env
client = anthropic.Anthropic()     # picks the key up automatically

resp = client.messages.create(
    model=MODEL,
    max_tokens=20,
    messages=[{"role": "user", "content": "Reply with: ok"}],
)
print(MODEL, "->", resp.content[0].text)
