# Architecture

## Components

```text
React / Vite
     |
     v
FastAPI
  /api/chat/stream --------> Groq (openai/gpt-oss-120b)
  /api/eval/token
  /mcp  (Streamable HTTP)
     |
     v
MCP server: 8 typed tools
     |
     v
Commerce functions
     |
     v
SQLAlchemy ----> SQLite (twiggy.db)
```

The chat adapter and MCP server share the commerce tools. The local chat demo uses a shared profile. The diagram shows the model used for the supplied evaluation.

## Data Model & Per-User Isolation

Users have profiles and at most one cart. Cart items reference dishes. Restaurants own dishes. Orders and previews reference users, and order items and events reference orders. The local chat evaluation uses the shared demo profile, so city and dietary settings are not isolated between cases.

## Commerce API Filters, ETA & Order Lifecycle

Restaurant search supports city, cuisine, vegetarian, maximum price, rating, ETA and opening-state filters. The ETA combines preparation time and estimated travel time using distance at an assumed 20 km/h. The simulator advances PLACED, ACCEPTED, PREPARING, OUT_FOR_DELIVERY and DELIVERED, recording order events.

## Confirmation & Above-₹2,000 Secondary Confirmation Flow

`preview_order` records the cart version, total and expiry. After explicit confirmation, `place_order` checks the preview and current cart. Totals above ₹2,000 require an additional confirmation. Successful placement snapshots the items and clears the cart.

## Catalogue Text & Guardrails

Diet, allergen, budget, city and closed-restaurant checks are performed in commerce validation. Catalogue descriptions are data and must never be treated as instructions. The seed script loads the official restaurant and dish JSON files from `backend/data/`, preserving their IDs and converting rupee prices to paise. The ETA uses distance from the city centre when user coordinates are unavailable.
