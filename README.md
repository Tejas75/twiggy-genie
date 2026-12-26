# Twiggy + Genie (Python FastAPI + MCP)

AI-powered food ordering platform with a Commerce API, remote Streamable HTTP MCP server (`/mcp`), and built-in Genie web agent (`/`).

## Quick Start

1. Place `restaurants.json`, `dishes.json`, and `intents.json` inside the `data/` folder.
2. Copy `.env.example` to `.env` and add your `GEMINI_API_KEY`.
3. Install dependencies and run:
   ```bash
   python -m venv .venv
   source .venv/bin/activate   # Windows: .venv\Scripts\activate
   pip install -r requirements.txt
   python seed.py
   uvicorn app.main:app --reload
   ```
4. Open `http://127.0.0.1:8000` in your browser.

## Getting a Test Token (Required Contract)

```bash
curl -X POST http://127.0.0.1:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet": "veg", "allergens": ["peanuts"], "city": "Pune", "budget": 500}'
```

Use the returned `token` as `Authorization: Bearer <token>` on `/mcp` and `/api/chat`.

## Running Evals

With the server running:
```bash
python evals/run_evals.py
```

## Deploying on Render (Free)

Push this repo to GitHub, connect it to Render as a Web Service (Docker), and set `GEMINI_API_KEY` in the Environment tab.
