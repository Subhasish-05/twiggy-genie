# Twiggy Genie

Twiggy Genie is a food-ordering prototype with three connected parts:

1. **Twiggy Commerce API** — authentication, profiles, restaurant catalogue, menus, carts, checkout, order history and simulated delivery.
2. **Twiggy MCP server** — exposes Twiggy operations to external MCP clients using Streamable HTTP and per-user bearer tokens.
3. **Genie storefront** — a responsive food-delivery-style website with browseable restaurants and menus, click-to-add cart, checkout dialogs, profile management, order history, live order tracking, voice input and an AI assistant drawer.

The supplied synthetic dataset is in `data/` (120 restaurants, 3,000 dishes and 40 sample intents).

## Requirements

- Python 3.11 or newer
- Node.js 20.9 or newer
- npm
- A Gemini API key for the Genie chat assistant

## Local setup (Windows PowerShell)

### 1. Backend setup

Open a terminal at the project root:

```powershell
cd backend
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `backend/.env` and set `GEMINI_API_KEY`. Keep the API key private; do not include `.env` in a ZIP or public repository.

### 2. Migrate and seed the database

Still inside `backend/`:

```powershell
python scripts/migrate_db.py
python seed.py
```

The seeder reads the canonical JSON files from the project-level `data/` folder. It preserves the provided restaurant and dish IDs. Running the seed script again updates existing records by ID rather than creating duplicates.

The default local database is `backend/twiggy.db` (created when the application starts). If you have an existing database, run the migration script before starting the updated backend. The migration adds the persistent high-value approval timestamp required by the order-confirmation flow.

### 3. Start the Commerce API

In the first backend terminal:

```powershell
uvicorn app.main:app --reload --port 8000
```

Useful URLs:

- API health: `http://localhost:8000/health`
- Interactive API documentation: `http://localhost:8000/docs`

### 4. Start the MCP server

Open a second terminal:

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
uvicorn mcp_server.server:app --reload --port 8001
```

MCP endpoint:

```text
http://localhost:8001/mcp
```

Test it with MCP Inspector:

```powershell
npx -y @modelcontextprotocol/inspector
```

Connect using Streamable HTTP and add this header:

```text
Authorization: Bearer <test-user-token>
```

Create a test token from `POST /api/eval/token` in the FastAPI docs. The required request shape is:

```json
{
  "diet": "veg",
  "allergens": ["peanut"],
  "city": "Bengaluru",
  "budget": 500
}
```

The response is `{ "token": "..." }`.

### 5. Frontend setup

Open a third terminal at the project root:

```powershell
cd frontend
npm ci
Copy-Item .env.local.example .env.local
npm run dev
```

Open `http://localhost:3000`.

The frontend environment file should contain:

```dotenv
NEXT_PUBLIC_API_URL=http://localhost:8000
```

Use the **Demo** option to create a fresh evaluation-style user, or use **Sign up** / **Log in** for an account. Demo mode supports the six dataset cities: Bengaluru, Mumbai, Delhi, Hyderabad, Chennai and Pune.

## Main user workflows

### Browse and order from the storefront

1. Sign in or enter through Demo.
2. Browse every restaurant in the selected city.
3. Open a restaurant to view its full menu.
4. Add eligible dishes to the cart, update quantities or remove items.
5. If the cart exceeds the current budget, Genie/storefront asks for explicit approval to increase it. Declining keeps the cart intact so the user can reduce items.
6. Review the order preview and confirm placement.
7. Orders above ₹2,000 require an additional confirmation, recorded server-side against the preview confirmation ID.

### Profile and order history

The Profile page lets a user update their name, address, city, dietary preference, allergens and default budget. My Orders shows previous orders, simulated current status, cancellation where permitted and a Reorder action. Reorder rechecks current restaurant opening status and the user's current diet/allergen rules.

### Live tracking

The order tracking panel uses the authenticated `/api/orders/{order_id}/events` SSE endpoint. Status changes are produced by the backend simulator because no real delivery-partner integration is provided in the assignment dataset.

### Voice

The microphone in Genie uses the browser Web Speech API for speech recognition. English (India) and Hindi recognition options are provided. Browser support and microphone permissions vary; use a current Chrome or Edge browser on localhost or HTTPS. Speech synthesis reads Genie replies aloud.

### Genie

The floating **Ask Genie** control opens the AI assistant drawer. Genie uses the same user's backend cart and MCP tools as the manual storefront. A user may browse and add dishes manually, then ask Genie to inspect or modify the same cart.

## Tests and quality checks

From `backend/` with the virtual environment active:

```powershell
python -m compileall -q app mcp_server scripts seed.py
python -m pytest -q tests
```

From `frontend/`:

```powershell
npm run typecheck
npm run lint
npm run build
```

Run the supplied intent evaluation from the project root while the Commerce API and MCP server are running and the Gemini API key is configured:

```powershell
$env:EVAL_LIMIT = "25"
python evals/run_evals.py
```

Run the full 40-intent suite with `$env:EVAL_LIMIT = "40"`. Results are written to `evals/results/latest.json` and `evals/results/latest.md`. Token-based cost is reported only when Gemini usage is returned and current input/output pricing rates are configured in `backend/.env`. Do not treat an unevaluated or stale report as a completed evaluation.

## Important API additions for the storefront

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/storefront/restaurants` | Full city catalogue, including closed restaurants; no restaurant description is exposed |
| PATCH | `/api/me` | Update user profile |
| POST | `/api/cart/budget/request` | Request a budget increase for the current cart |
| POST | `/api/cart/budget/approve` | Approve a one-time budget-increase request |
| POST | `/api/orders/preview` | Generate a short-lived order confirmation ID |
| POST | `/api/orders/high-value/approve` | Record additional approval for orders above ₹2,000 |
| POST | `/api/orders/place` | Place an order with a valid preview confirmation ID |
| GET | `/api/orders` | List the authenticated user's order history |
| POST | `/api/orders/{order_id}/reorder` | Rebuild a previous order in the current cart after revalidation |
| GET | `/api/orders/{order_id}/events` | Stream simulated order status updates using SSE |

The eight required MCP tools remain available: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order` and `cancel_order`. Additional helpers include cart edits, budget approvals, high-value approval and usual-order lookup.

## Prototype limitations

- Orders are simulated; no live restaurant, courier or payment provider is connected.
- There is no payment capture. The displayed total is based on the dish prices in the supplied dataset; the dataset does not define delivery fees or tax rules.
- ETA uses the supplied restaurant coordinates, the user's saved location/city-centre fallback and a documented assumed delivery speed.
- Dish and restaurant card artwork is illustrative; the supplied dataset has no restaurant or dish image URLs.
- Allergen checks use the dataset's labels and cannot guarantee against cross-contamination.
- The browser voice feature depends on Web Speech API support and user permission.

## Project folders

```text
.
├── backend/       FastAPI Commerce API and MCP server
├── frontend/      Next.js storefront and Genie drawer
├── data/          Supplied dataset JSON/CSV and README
├── evals/         Evaluation runner and result outputs
├── ARCHITECTURE.md
└── README.md
```
