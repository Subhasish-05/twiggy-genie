# Final implementation and verification notes

## Added to the storefront

- New illustrated landing page with a locally bundled food-photography hero image.
- Demo profile, signup and login entry points.
- City-based restaurant catalogue that returns all restaurants in the selected dataset city, rather than hiding restaurants with no profile-eligible dish.
- Full restaurant menus with dietary/allergen eligibility labels and disabled Add buttons for ineligible/closed items.
- Manual add-to-cart, quantity changes, remove item and cart drawer.
- Budget-increase dialog. Cart additions are retained when the current budget is exceeded; the user can approve a new limit or keep the cart and reduce items.
- Order preview and explicit checkout confirmation dialogs, including a second approval for orders over ₹2,000.
- Editable profile and preference fields.
- Order history, reorder and cancellation controls where permitted.
- SSE-based simulated live order tracking.
- Genie side drawer, visible tool trace, voice input (English/Hindi recognition where browser-supported) and spoken replies.

## Backend changes made for the storefront

- `GET /api/storefront/restaurants` exposes the full catalogue for the selected city without exposing restaurant descriptions.
- `PATCH /api/me` updates the authenticated user's profile.
- `POST /api/cart/budget/request` and `/api/cart/budget/approve` implement the explicit budget-increase flow.
- `POST /api/orders/preview`, `/api/orders/high-value/approve` and `/api/orders/place` implement the manual checkout sequence.
- `GET /api/orders` returns the authenticated user's order history.
- `POST /api/orders/{order_id}/reorder` recreates a previous order only after rechecking restaurant availability and user dietary/allergen restrictions.
- High-value approval is persisted on the order-confirmation record rather than held in process memory.
- Allergen comparison uses canonical names and aliases.
- An explicit add-to-cart argument cannot silently raise the currently approved budget; increasing it requires the separate approval flow.
- CORS origins are configurable through `CORS_ORIGINS`.

## Verification performed in this environment

- Dataset seeding: **120 restaurants and 3,000 dishes**.
- Backend Python compilation: passed.
- Backend pytest suite: **18 passed**.
- Frontend TypeScript check (`tsc --noEmit`): passed.
- Frontend ESLint check: passed.

## Checks that still need to be run on the developer's Windows PC

- `npm ci` followed by `npm run build`. The review environment is Linux, while the uploaded `node_modules` contained the Windows SWC binary. The Linux SWC binary was not present and could not be downloaded because the build environment had no npm registry network access. This is an environment limitation; the TypeScript and ESLint checks passed. Reinstall dependencies on Windows so npm selects the Windows-native binary.
- Run the app with the developer's actual Gemini API key and exercise chat streaming and tool calls.
- Connect MCP Inspector (or Claude Desktop/Cursor) to the running `/mcp` endpoint and test all required tools.
- Run `python evals/run_evals.py` for 25 or all 40 supplied intents with the real LLM configuration, then publish the actual generated metrics. No fresh LLM evaluation results are claimed by this package.
- Verify deployment using PostgreSQL and production HTTPS/CORS/MCP URLs before submission.

## Known prototype limitations

- Restaurant/dish records do not contain image URLs, so catalogue thumbnails are illustrative emoji/colour treatments. The landing and storefront hero use a generated local food photograph.
- Restaurant locations are supplied, but user signup currently defaults delivery coordinates to the selected city's centre unless coordinates are supplied. ETA is an estimate, not live routing.
- Orders and delivery status are simulated. No real restaurant, courier or payment provider is connected.
- Allergen checks rely on the dataset's declared labels and cannot establish cross-contamination safety.
- Browser voice recognition depends on Web Speech API support and microphone permission. It is not supported equally across all browsers.
