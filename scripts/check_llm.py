from dotenv import load_dotenv
import anthropic

load_dotenv()                      # reads ANTHROPIC_API_KEY from .env
client = anthropic.Anthropic()     # picks the key up automatically
MODEL = "claude-haiku-5-5"         # small, fast, cheap: right for short explanations

resp = client.messages.create(
    model=MODEL,
    max_tokens=20,
    messages=[{"role": "user", "content": "Reply with: ok"}],
)
print(MODEL, "->", resp.content[0].text)
