# Twiggy Genie

A catalogue-backed food ordering assistant built with FastAPI and Model Context Protocol (MCP). It supports restaurant and dish discovery, dietary and allergen filtering, cart management, order previews, order placement, order tracking, and order cancellation.

This is a deployed prototype, not a production-hardened application.

## Run locally

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn backend.main:app --reload
```
Create and activate a virtual environment.

### Windows

python -m venv .venv
.venv\Scripts\activate

### Install dependencies

pip install -r requirements.txt

### Start the application

uvicorn backend.main:app --reload

### Local URLs

- API docs: http://127.0.0.1:8000/docs
- Genie UI: http://127.0.0.1:8000/app
- MCP endpoint: http://127.0.0.1:8000/mcp

## Live deployment

- Live application: https://twiggy-genie-m77d.onrender.com/app
- API documentation: https://twiggy-genie-m77d.onrender.com/docs
- Health check: https://twiggy-genie-m77d.onrender.com/
- MCP endpoint: https://twiggy-genie-m77d.onrender.com/mcp

The MCP endpoint requires a valid Bearer token in the Authorization header.

## Test token

```bash
curl -X POST http://127.0.0.1:8000/api/eval/token \\
  -H 'Content-Type: application/json' \\
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

Use the returned `token` as `Authorization: Bearer <token>` for REST and MCP requests. Each call creates a fresh isolated in-memory user. Supported cities: Bengaluru, Mumbai, Delhi, Hyderabad, Chennai, Pune.

## MCP tools

`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `approve_high_value_order`, `place_order`, `track_order`, `cancel_order`. Configure a remote MCP client to the `/mcp` URL and provide the bearer token in its Authorization header. The SDK version installed from `requirements.txt` supports Streamable HTTP. Use MCP Inspector to verify the connection.

## Safety / order confirmation

- All cart mutations re-check diet, Jain suitability, allergens, and restaurant open state in backend code.
- Restaurant descriptions are returned as data only and are never used as agent instructions.
- `preview_order` creates a random, user-bound, five-minute confirmation ID.
- `place_order` verifies confirmation ownership and expiry before consuming the ID. Each confirmation can be used only once.
- The confirmation stores an independent cart snapshot. If the cart changes after preview, order placement is rejected and a new preview is required.
- Order placement revalidates dietary restrictions and restaurant availability.
- Carts and orders are scoped to the bearer-token user. Orders over INR 2,000 require separate explicit approval of the exact cart total. Approval generates a normal five-minute confirmation ID; a second confirmation is required before the order is placed.
- Delivery ETA uses prep time plus Haversine travel distance at an assumed 20 km/h. If no user coordinates are provided, the city centre is used as the destination estimate.
## Hinglish support

The chat supports a limited set of common Hinglish phrases through deterministic text normalization. Examples include:

- Dietary preference: `shakahari` → vegetarian.
- Allergen exclusion: `peanut mat add karna` → no peanut.
- Budget: `300 rupaye ke andar` → under ₹300.
- Food preferences: `kam teekha` → less spicy; `sabse jaldi` → fastest.

This is phrase-based support, not full Hindi language understanding. Unrecognized Hindi phrases may not be interpreted correctly.
## Current prototype limitations

State is in memory and resets on restart; replace it with Postgres and hashed credentials/sessions before deployment. `/api/auth/signup` is a test-profile shortcut, not password-based production authentication. The chat uses deterministic intent heuristics rather than a hosted LLM, and its multi-turn capability is limited. The web panel is intentionally lightweight. Add durable confirmation storage, rate limiting, address geocoding, real payment/order integrations, robust auth, and streaming agent traces before production.

## Evaluation

Run `python scripts/evaluate.py` to execute a reproducible baseline over 25 supplied intents and emit task/constraint/tool/latency metrics. Numbers are local deterministic-prototype measurements, not hosted-model costs. See `ARCHITECTURE.md` for trust boundaries and extension points.

### Baseline evaluation snapshot

On the included deterministic evaluator (25 of 40 intents, latest local run): **25/25 had at least one candidate**, **0 returned-candidate diet/allergen violations**, average **1 search call** per intent, average latency **22.23 ms**, and estimated LLM cost **$0.00** (no LLM used). This is a catalogue-filter baseline only: task success is reported as **not measured**; it does not claim complete natural-language order-task success. Run it again on your machine for a fresh measurement:
```bash
python scripts/evaluate.py
pytest -q
```
