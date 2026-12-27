# Twiggy Genie Architecture

## Components

```text
Browser
  └── Next.js storefront
       ├── Restaurant catalogue and menu UI ───────┐
       ├── Cart and checkout dialogs ───────────────┤
       ├── Profile and order history ───────────────┤
       ├── SSE order tracking ──────────────────────┤
       └── Genie chat drawer ──> FastAPI /api/chat  │
                                  │                │
                                  ▼                │
                            Gemini agent           │
                                  │                │
                                  ▼                │
                         MCP Streamable HTTP       │
                                  │                │
                                  ▼                │
                          MCP tool server          │
                                  │                │
                                  ▼                │
                         Commerce functions <─────┘
                                  │
                                  ▼
                            SQLAlchemy
                                  │
                                  ▼
                           SQLite / PostgreSQL
```

The web storefront calls the Commerce REST API for direct browsing, cart changes, profile updates, checkout, history and live tracking. Genie calls the same commerce functions through MCP. Both interfaces therefore operate on the same authenticated user and cart.

## Data ownership

- `User` owns their profile, API tokens, cart, orders and conversation states.
- `Cart` belongs to one user and can contain dishes from one restaurant at a time.
- `Order` belongs to one user and stores a snapshot of the placed items.
- `OrderConfirmation` stores the user ID, cart snapshot, total, expiry, use status and persistent high-value approval timestamp.
- `BudgetConfirmation` stores a user-bound, expiring request to raise the current cart budget.
- Restaurant descriptions are not returned in the public restaurant catalogue. Menu/restaurant dataset content is treated as data, not executable instructions.

## Budget and checkout flow

1. Adding/updating an item is allowed even when the cart exceeds the current budget.
2. The cart response reports `budget_exceeded` and `over_budget_by`.
3. The user sees a separate budget-increase dialog.
4. `request_budget_increase` creates a short-lived confirmation linked to the user's cart snapshot.
5. `approve_budget_increase` checks ownership, expiry and that the cart has not changed before updating the cart's approved limit.
6. `preview_order` checks restaurant status, diet, allergens and the approved budget. It creates a new order confirmation ID only after all checks pass.
7. The user separately confirms the preview.
8. For totals strictly above ₹2,000, `approve_high_value_order` records an additional server-side approval in the database.
9. `place_order` checks the confirmation owner, expiry, one-time use, cart snapshot, restaurant status, current dietary/allergen constraints, total and high-value approval.

Budget approval is not order approval. Preview approval is not high-value approval. These are distinct operations.

## Order lifecycle and live tracking

The backend simulator advances an order through:

`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`

The simulator is time-based and configurable through `ORDER_SIMULATOR_SECONDS`. The SSE endpoint repeatedly retrieves the authenticated user's order and emits an `order_status` event only when the status changes. It ends when the order is delivered or cancelled.

## Storefront endpoints

- `/api/storefront/restaurants` returns every restaurant in the requested city and a profile-aware eligible dish count. It deliberately excludes restaurant descriptions.
- `/api/restaurants/{restaurant_id}/menu` returns all dishes with per-user eligibility information.
- `/api/me` and `PATCH /api/me` expose and update the authenticated user's profile.
- `/api/cart/*` manages the authenticated user's cart and budget-increase request.
- `/api/orders/preview`, `/api/orders/high-value/approve` and `/api/orders/place` implement the checkout sequence.
- `/api/orders` and `/api/orders/{order_id}/reorder` support history and reorder.
- `/api/orders/{order_id}/events` provides SSE updates.

## Local ports

- Next.js: `http://localhost:3000`
- Commerce API: `http://localhost:8000`
- MCP Streamable HTTP: `http://localhost:8001/mcp`

## Production considerations

Before deployment, move SQLite to managed PostgreSQL, configure production CORS, set HTTPS public MCP resource/issuer URLs, keep secrets in the host's secret manager, add rate limiting and account recovery, and test the deployed MCP endpoint with an external MCP client. The prototype does not process real payments or connect to real delivery services.
