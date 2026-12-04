# Kanakku

Kanakku is a multi-user monthly finance app with personal income and expense tracking, anonymous shared bill splits, a repayment-aware Friends paid expense category, inline undo, and a private spending analyzer.

## Project layout

```text
backend/
  api/          Auth, finance, history, analyzer, telemetry, admin routes
  core/         Configuration, SQLite/PostgreSQL access, JWT/password security, JSON logs
  services/     Domain services
  main.py       FastAPI app, middleware, startup and router registration
src/
  features/
    admin/      Administrator usage dashboard
    auth/       Sign-in and registration
    finance/    Personal finance views and entry forms
    guide/      In-app user manual
  shared/       API client, types and formatting helpers
```

## Local setup

1. Copy `.env.example` to `.env`. Replace the JWT secret with a random value of at least 32 characters and set a unique admin email/password (minimum 12 characters).
2. Install and start the API:

   ```powershell
   python -m pip install -r backend\requirements.txt
   python -m uvicorn backend.main:app --reload
   ```

3. In another terminal, start the frontend:

   ```powershell
   npm install
   npm run dev
   ```

4. Open `http://localhost:5173`. Sign in with the bootstrap admin account or create a standard user account.

The SQLite database defaults to `backend\data\kanakku.sqlite3` and is created on first launch. Existing single-user entries with no owner are assigned to the first bootstrap administrator during startup. Back up the database before deploying schema changes.

## Render deployment

Deploy the repository root as a Python web service so the FastAPI backend can serve both the API and the built React app from one origin. Set the build command to `npm ci && npm run build && python -m pip install -r backend/requirements.txt`, the start command to `python -m uvicorn backend.main:app --host 0.0.0.0 --port $PORT`, and the health check path to `/api/health`. The build creates `dist/`; the backend serves its homepage and assets. Configure production secrets and use PostgreSQL for persistent data; Render's free web-service filesystem is ephemeral.

## Neon PostgreSQL setup

The backend supports Neon PostgreSQL through `DATABASE_URL`. In the Neon Console, open your project and select **Connect** to copy the PostgreSQL connection string. Keep it private; do not put it in source control or paste it into chat. Put it in the backend `.env` file:

```dotenv
DATABASE_URL=postgresql://<user>:<password>@<host>/<database>?sslmode=require
```

Install backend dependencies again after pulling the Postgres driver, then restart the API:

```powershell
python -m pip install -r backend\requirements.txt
python -m uvicorn backend.main:app --reload
```

When `DATABASE_URL` is non-empty it takes precedence over `KANAKKU_DATABASE`, and the backend initializes the PostgreSQL schema on startup. When it is empty, the app continues to use SQLite. Use a Neon connection string with TLS enabled (`sslmode=require`).

**Changing `DATABASE_URL` does not copy data from SQLite.** The app initializes the target schema but does not migrate existing accounts, entries, or history. Keep using SQLite until you have a verified backup and a separately tested data migration; do not point production at an empty Neon database expecting local records to appear.

## Authentication and account isolation

- Passwords are stored as Argon2id hashes. The API issues short-lived JWT sessions in HTTP-only, SameSite cookies and checks a CSRF token for authenticated writes.
- Finance responses are cached in tab-scoped `sessionStorage`, separated by account and month, so page navigation can reuse loaded data. Cached data is refreshed after finance changes and when the app opens; it is cleared when signing out or when the session expires. This is only a display-performance cache: the backend still authenticates and authorizes every API request. Session cookies hold authentication state, not financial records.
- Google sign-in is optional. Configure `OAUTH_CLIENT_ID` and `OAUTH_CLIENT_SECRET` in the backend `.env`; the secret is only used server-side. The backend checks the OAuth state, retrieves the Google user profile over HTTPS, and requires a verified email. A verified Google address can link to an existing account with the same email. Set `OAUTH_REDIRECT_URI` only when you need an explicit callback URL; otherwise it is derived from the request. Add that exact callback URL to the Google OAuth client's authorized redirect URIs. If the callback is registered directly to FastAPI (for example `http://127.0.0.1:8000/api/auth/google/callback`), set `OAUTH_FRONTEND_URL` to the frontend origin (for example `http://127.0.0.1:5173`); it must also appear in `KANAKKU_FRONTEND_ORIGINS`. The login flow returns to the frontend after authentication. OAuth callback query parameters are redacted from Uvicorn access logs.
- Public registration creates regular user accounts. The first admin is seeded once from `KANAKKU_ADMIN_EMAIL` and `KANAKKU_ADMIN_PASSWORD`; the database role is not re-created or reset on later startup. Remove the bootstrap password from `.env` after the first successful startup.
- Set `APP_ENV=production` and a strong `KANAKKU_JWT_SECRET` in deployment. `COOKIE_SECURE` is enabled automatically in production; serve the app over HTTPS. Configure `KANAKKU_FRONTEND_ORIGINS` to the exact deployed frontend origins.
- Every finance query and write is scoped to the authenticated user. Admin endpoints expose aggregate usage and account activity, not transaction details or chat text.

## AI analyzer configuration

The analyzer works locally with no provider credentials. To enable a remote OpenAI-compatible chat-completions provider, set:

```dotenv
AI_API_URL=https://provider.example/v1/chat/completions
AI_API_KEY=your-provider-key
AI_MODEL=your-model-name
AI_INPUT_COST_PER_1M=0
AI_OUTPUT_COST_PER_1M=0
```

The backend sends monthly aggregates for the signed-in user and their question; transaction descriptions are not included. Questions and answers are not persisted or copied into application audit logs. Provider token usage and the configured per-million-token rates are recorded for estimated USD cost reporting. A configured provider failure is surfaced to the user rather than silently switching providers.

## Activity, administration, undo and redo

- JSON request logs are written to stdout with request ID, path, status, and timing; credentials, cookies, request bodies, chat prompts, and finance descriptions are excluded.
- The audit trail records account events, page visits, finance action types, and analyzer usage. It intentionally excludes transaction amounts, notes, and chat contents.
- Administrators can view user counts, active users, transaction/calculation counts, AI request/token/cost totals, daily provider usage, and recent audit events.
- Undo and redo create reversible ledger state rather than deleting financial history. They are per-account, ordered stacks; a new action clears that account's redo stack. Repayments must be undone before their shared expense can be undone.

## Using Kanakku

- Add salary or other income from **Add income**. Add spending from **Add expense** and choose a category such as Fuel, Utilities, Gym, or Subscriptions.
- To track money you covered for one person, choose **Friends paid** as the expense category and enter their name. It is recorded as an expense; in Transactions, use **Partial** to record some repayment or **Paid** to record the remaining amount. The expense stays in your transaction history and its outstanding balance updates.
- Edit or delete expenses from the Transactions list. A confirmation notice provides an inline **Undo** for the most recent change. If a transaction has repayments or member settlements, undo those first before editing or deleting its parent expense.
- Under **Shared expenses**, enter the full bill amount and the number of people including yourself. The bill is recorded once as an expense; the other members' shares are tracked anonymously as Member 1, Member 2, and so on. The owner absorbs any cent-rounding remainder.
- Choose **Paid** when a member repays you; that share is added back to your available balance. Choose **I covered it** when you paid their share; that share is marked settled without recording income. Settled members remain visible in the split history. This anonymous split flow is separate from the Friends paid expense category.
- Ask the analyzer about this month's spending, categories, trends, or outstanding shared balances. The local analyzer uses account-scoped aggregates; an optional OpenAI-compatible provider can be configured as described above.
- Open **User guide** in the app for the same workflow and an overview of income, transactions, splits, repayments, and undo.

## Validation

```powershell
npm run build
python -m unittest
```

SQLite remains the default for local development. PostgreSQL/Neon is available for deployment; configure production secrets and verify database backups and restore procedures before cutover. The application does not currently migrate existing SQLite records automatically.
