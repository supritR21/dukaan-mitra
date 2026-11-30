# Phase 5 assistant

Open **Business assistant** from any shop dashboard. Conversations are private to the signed-in shop member. Type in Hindi, English, or Hinglish. Examples:

- `How much did I sell today?`
- `Which product made the most profit this month?`
- `What is running low in stock?`
- `I sold 2 kg rice for ₹100`
- `मैंने 5 किलो चावल ₹300 में बेचा`
- `I paid ₹300 electricity bill`
- `Add 50 kg of a new product called Basmati Rice; it costs ₹60 and sells for ₹80 per kg`
- `रमेश कुमार नाम का नया ग्राहक जोड़ो`
- `चावल और Rice एक ही सामान हैं` (save a verified product alias after review)

The default `LLM_PROVIDER=auto` uses GPT structured extraction when `OPENAI_API_KEY` is set, and falls back to a constrained offline mock without a key. Set `LLM_PROVIDER=mock` to force the offline parser. The provider returns structured intents only. Database access, calculations, validation, and mutations happen in server-side shop-scoped tools. An API key is never sent to the browser.

The LangGraph supervisor validates membership, extracts ordered intents, routes them to domain agents, prepares a read result or write preview, and normally interrupts before a write. Owner-enabled Quick Action can execute one explicit, low-value routine transaction immediately; larger or sensitive writes still require approval. On resume, it checks membership and business values again. A changed price or stock invalidates the preview. Existing operation idempotency keys and assistant audit rows prevent repeat writes. Related multi-step writes execute in one database transaction; a later failure rolls them all back.

Product and customer names are resolved by the same shop-scoped service. It preserves Devanagari vowel marks, normalizes punctuation and whitespace, checks canonical names and verified aliases, then uses GPT-generated translation or transliteration candidates and conservative fuzzy matching against actual shop records. Ambiguous matches prompt the shopkeeper to clarify. Spoken variants are not saved as aliases automatically; an explicit, reviewed alias command can save one. Customer aliases are stored by the `c84e5d2a19f0` migration.

The assistant can create a product with or without initial stock, create a customer, update prices or customer phone, and save verified aliases. Product creation uses the same catalog service as the manual form. Initial stock creates an inventory batch and movement; a stated supplier purchase uses the purchase service and can receive it in the same transaction. A new customer followed by a credit sale is planned in order and committed atomically after the named products, quantities, and payment details are validated. Missing units, prices, or names are requested in conversation; the prior turns remain in PostgreSQL and the LangGraph checkpoint.

## API

All routes require a Bearer token and shop membership under `/api/v1/shops/{shop_id}/assistant`:

| Route | Purpose |
| --- | --- |
| `GET/POST /conversations` | List or create conversations |
| `GET /conversations/{id}` | Read messages and pending preview |
| `POST /conversations/{id}/messages` | Submit a text command with a UUID `request_id` |
| `POST /conversations/{id}/messages/stream` | Receive SSE `status`, post-commit `mutation`, `delta`, and `done` events |
| `POST /conversations/{id}/requests/{request_id}/resume` | Send `{"decision":"approve"}` or `{"decision":"reject"}`; optional indexed edits on approval |

Supported edit fields are `quantity` for a one-product step, `amount`, and `payment_method`. The backend validates edits against the current catalog, stock, balances, and purchase state before execution. The `request_id` makes repeated message submissions return the same result.

PostgreSQL stores assistant conversations, messages, requests, audit events, and LangGraph checkpoints. Alembic manages the assistant tables; LangGraph initializes its checkpoint tables at backend startup. The mock provider is intentionally limited and asks for clarification when it cannot safely map a command. Phase 6 adds Wispr Flow dictation guidance and browser voice playback.
