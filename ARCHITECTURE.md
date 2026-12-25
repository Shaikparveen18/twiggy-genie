# Architecture

```text
MCP client (Claude/Cursor/Inspector) ── bearer token ──┐
                                                       ├── FastAPI + MCP Streamable HTTP
Genie browser ── REST chat/cart/profile ───────────────┘       │
                                                               ├── Profile + auth token store
                                                               ├── Commerce rules / safety checks
                                                               ├── Dataset catalogue (120 restaurants / 3,000 dishes)
                                                               ├── Per-user cart + orders + confirmation registry
                                                               └── Order lifecycle simulator
```

## Trust boundaries

Catalogue descriptions and dish/restaurant fields are untrusted data. They may be shown to users but must never be concatenated into system/developer instructions. Eligibility is computed by backend code (`safe_dish`) for every search and add-to-cart operation. Cart validation is repeated at preview and placement.

## Confirmation invariant

A preview creates a cryptographically random ID bound to the authenticated user, an independent copy of the current cart snapshot, total, expiry, and delivery address. The cart snapshot copies each item dictionary so later cart mutations cannot silently modify the saved preview. Placement requires that exact ID, verifies owner and expiry, consumes the confirmation once, compares the current cart against the saved snapshot, and re-runs eligibility and restaurant availability checks before creating the order. A changed cart requires a new preview. This prevents a model prompt alone from authorizing checkout.
## ETA

ETA = dish prep minutes + Haversine distance / assumed 20 km/h. If the profile lacks coordinates, the relevant city centre is the destination proxy. A production app should geocode and store the user's delivery address and use a road-routing provider.

## Production changes

Use PostgreSQL transactions and foreign keys for users/carts/orders/confirmation records; password hashing and short-lived signed sessions; server-side MCP auth middleware validated against persistent sessions; idempotency keys; structured audit logs; background queue for status transitions; LLM tool-calling with schema-constrained arguments; SSE for streaming; and deployment secrets/HTTPS/rate limits. Ensure order and confirmation state changes are transactional.
