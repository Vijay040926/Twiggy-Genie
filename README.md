# Twiggy Genie

A local food-ordering prototype with FastAPI, a Streamable HTTP MCP server, SQLAlchemy/SQLite, Groq chat and a React/Vite interface.

## Quick Start & Deployment

Use Python 3.11+ and Node.js 18+. From the repository root in PowerShell, install dependencies and copy the environment template.

```powershell
python -m pip install -e ".[test]"
python -m pip install pytest
Copy-Item .env.example .env
```

Set `GROQ_API_KEY` in `.env` and set `LLM_MODEL=openai/gpt-oss-120b` for the model used in the supplied evaluation. Shell environment variables take precedence. Keep `.env` local.

Seed a fresh SQLite database from the official catalogue, then start FastAPI.

```powershell
python -m backend.scripts.seed
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

The seed command refuses to overwrite an existing catalogue. If the database is already seeded, skip that command. The API documentation is at [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs).

In a second terminal, from the repository root, start the web app.

```powershell
cd frontend
npm install
npm run dev
```

Open the URL printed by Vite. Its development proxy forwards API requests to port 8000. For a production frontend build, run `npm run build` in `frontend`. Deploy the resulting `dist/` with a host that forwards API requests to the FastAPI service. Configure the database URL and Groq settings in the backend environment.

Run the backend tests from the repository root. The latest local verification passed 20 tests and 30 subtests.

```powershell
python -m pytest
```

## MCP Server Connection

The Streamable HTTP endpoint is `http://127.0.0.1:8000/mcp`. Start the backend first.

### Getting a Test Token (Automated Tests & MCP Inspector)

Mint a fresh per-user Bearer token via `POST /api/eval/token`:

```powershell
curl.exe -X POST [http://127.0.0.1:8000/api/eval/token](http://127.0.0.1:8000/api/eval/token) `
  -H "Content-Type: application/json" `
  -d '{"diet":"jain","allergens":["peanuts"],"city":"Bengaluru","budget":500}'

## Evaluation Results

Supplied `--limit 25` run using `openai/gpt-oss-120b` and the shared demo profile.

| Metric | Result |
|---|---:|
| Cases | 25 |
| Task success rate | 28.0% |
| Constraint violations (total) | 60 |
| Food-safety violations | 0 |
| City/profile mismatches | 60 |
| Other violations | 0 |
| Average tool calls | 0.96 |
| Average latency (ms) | 5640.4 |
| Estimated cost (USD) | 0.005088 |

### Eval Findings & Progression

The initial `openai/gpt-oss-20b` run scored 5.0%. The reported causes were Groq free-tier daily request limit exhaustion (HTTP 429) and strict error scoring.

The model was switched to `openai/gpt-oss-120b`, exponential backoff retries were added, and food-safety counts were separated from city/profile mismatches in `evals/metrics.py`. The saved results were audited for the mismatch breakdown.

The supplied latest run scored 28.0% with 0 reported backend/stream crashes, 0 observed food-safety violations and an estimated cost of $0.005088. All 60 flagged mismatches were Bengaluru city mismatches. The local chat harness uses the shared Bengaluru demo profile, so these results do not establish per-profile performance. The cost is the estimate recorded in the results file using its configured token rates, and may differ from actual billing for the selected model.

The runner uses heuristic scoring against `backend/data/intents.json`. Run it with the backend available and a configured Groq key.

```powershell
python -m evals.run --limit 25
```

Results are saved to `evals/results/latest.json`. Use `--input-price` and `--output-price` to set the applicable USD rates per million tokens.

## Guardrails & Safety

Commerce validation checks the profile diet and allergens, rejects closed restaurants and checks the profile city. Order placement checks the budget, the preview and the additional confirmation flag for totals above ₹2,000. Catalogue descriptions are untrusted data and must never be interpreted as instructions. The observed zero food-safety count covers the evaluated evidence only.

## Architecture

See [ARCHITECTURE.md](docs/ARCHITECTURE.md) for the component diagram, data model, ETA and order lifecycle.
