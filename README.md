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

When adding income, choose **Salary** or **Other income** and use the actual credited date. The analyzer can report spending since the latest salary entry and compare the daily spending pace with the previous salary-to-salary cycle. Other income is counted in income totals but does not reset the salary cycle. Existing `Salary & income` entries continue to serve as salary-cycle anchors.

Use **Trips** to start one active trip at a time, optionally set a budget, and automatically tag new expenses and shared bills. You can exclude unrelated expenses while trip mode is active. Trip-tagged expenses remain part of the ordinary monthly balance; trip reports separately show gross spending, repayments, net spending, and categories. Finishing a trip archives it without deleting its records, and completed trips can be reopened.

### Announcing updates to users

Before deploying a release with user-facing changes, add a new item with a unique `id`, title, publication date, and concise feature descriptions to `backend/core/release_notes.py`. Include that update with the code pushed to GitHub. Once the deployment is live, users see the release notes in an in-app dialog the next time they visit; their seen status is saved per account. The persistent **What’s new** button lets them open the release history again. This is in-app only; it does not send email or push notifications.

## Render deployment

Deploy the repository root as a Python web service so the FastAPI backend can serve both the API and the built React app from one origin. Set the build command to `npm ci && npm run build && python -m pip install -r backend/requirements.txt`, the start command to `python -m uvicorn backend.main:app --host 0.0.0.0 --port $PORT`, and the health check path to `/api/health`. The build creates `dist/`; the backend serves its homepage and assets. Configure production secrets and use PostgreSQL for persistent data; Render's free web-service filesystem is ephemeral.

## Google Cloud Run deployment

The root `Dockerfile` builds the React app and packages it with FastAPI, so the frontend and API are served from one Cloud Run origin. This guide keeps the existing Neon PostgreSQL database; it does not create a Cloud SQL instance or migrate records.

### 1. Create a Google Cloud project and prepare the CLI

Create a project in the [Google Cloud Console](https://console.cloud.google.com/) and link billing. The introductory $300 credit is for eligible new customers and is valid for 90 days; it is not a permanent allowance. Add a billing budget and email alerts before deploying. Budget alerts are notifications, not a hard spending cap. Check [current Free Trial details](https://cloud.google.com/free/docs/free-cloud-features) and [Cloud Run pricing](https://cloud.google.com/run/pricing).

Install and initialize the [Google Cloud CLI](https://cloud.google.com/sdk/docs/install), then in PowerShell set your project ID and region (Mumbai is a nearby Cloud Run Tier 1 region):

```powershell
gcloud auth login
$PROJECT_ID = "your-google-cloud-project-id"
$REGION = "asia-south1"
gcloud config set project $PROJECT_ID
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com
```

### 2. Prepare secrets before deploying

In **Security → Secret Manager**, create secrets for:

- `kanakku-database-url`: the Neon connection string. Prefer a separate Neon branch for a GCP test deployment so test writes do not affect production.
- `kanakku-jwt-secret`: generate a new secret locally with `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
- `kanakku-admin-bootstrap-password`: a unique strong password for the initial administrator.
- `kanakku-google-client-secret`: optional; only needed if enabling Google sign-in.

Enter secret values directly in Secret Manager, not in source files, command history, or chat. The first value you add becomes secret version `1`; the commands below pin that version. Grant the Cloud Run **runtime service account** access to only the secrets this service needs (`Secret Manager Secret Accessor` on each secret). The deployer identity and the runtime service identity are separate; the runtime identity must be allowed to read referenced secrets.

Set `KANAKKU_ADMIN_EMAIL` as a regular environment variable. Both bootstrap values are only required until the first startup creates the admin. After confirming that account can sign in, remove **both** variables together (the app requires them to be configured as a pair):

```powershell
gcloud run services update kanakku --region $REGION --remove-secrets KANAKKU_ADMIN_PASSWORD --remove-env-vars KANAKKU_ADMIN_EMAIL
```

Do not remove the JWT secret or database URL.

### 3. Build and deploy

From the repository root, build and run the image locally if Docker is installed:

```powershell
docker build -t kanakku:local .
```

Then deploy from the repository root. Cloud Build uses the Dockerfile and builds the frontend as part of the image:

```powershell
gcloud run deploy kanakku `
  --source . `
  --region $REGION `
  --allow-unauthenticated `
  --min 0 `
  --max 2 `
  --memory 512Mi `
  --cpu 1 `
  --set-env-vars "APP_ENV=production,KANAKKU_ADMIN_EMAIL=you@example.com" `
  --set-secrets "DATABASE_URL=kanakku-database-url:1,KANAKKU_JWT_SECRET=kanakku-jwt-secret:1,KANAKKU_ADMIN_PASSWORD=kanakku-admin-bootstrap-password:1"
```

Replace the example admin email. Keep `--allow-unauthenticated`: the web service must be publicly reachable, while Kanakku's own login/JWT checks protect account and finance APIs. The container listens on Cloud Run's injected `PORT`; `/api/health` is the health endpoint.

Get the service URL and set the exact same-origin return/callback configuration:

```powershell
$SERVICE_URL = gcloud run services describe kanakku --region $REGION --format "value(status.url)"
$CALLBACK_URL = "$SERVICE_URL/api/auth/google/callback"
gcloud run services update kanakku --region $REGION --update-env-vars "KANAKKU_FRONTEND_ORIGINS=$SERVICE_URL,OAUTH_FRONTEND_URL=$SERVICE_URL,OAUTH_REDIRECT_URI=$CALLBACK_URL"
```

If enabling Google sign-in, set `OAUTH_CLIENT_ID` as an environment variable and map `OAUTH_CLIENT_SECRET` to `kanakku-google-client-secret` in Cloud Run. Add `$CALLBACK_URL` exactly as an **Authorized redirect URI** in the Google OAuth client. The authorized JavaScript origin is `$SERVICE_URL`. Redeploy/restart after changing secrets or environment settings.

For example, after granting the runtime service account access to the Google client secret and adding its first version in Secret Manager:

```powershell
gcloud run services update kanakku `
  --region $REGION `
  --update-env-vars "OAUTH_CLIENT_ID=your-client-id.apps.googleusercontent.com" `
  --update-secrets "OAUTH_CLIENT_SECRET=kanakku-google-client-secret:1"
```

### 4. Verify and control costs

Open `$SERVICE_URL` in a browser and confirm the page loads. Also check:

```powershell
Invoke-RestMethod "$SERVICE_URL/api/health"
```

It should return `status: ok`. Test sign-in, add a small test entry, then check the corresponding Neon test branch. Check Cloud Run logs and billing reports after deployment. `--max 2` and `--min 0` limit/scale down compute, but do not cap total billing. Cloud Run, Cloud Build, Artifact Registry storage, network egress, and external Neon usage can have separate costs. Delete the test Cloud Run service and unused images/secrets when finished learning; take care not to delete a secret or database that another deployment uses.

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
- To track money you borrowed, open **Borrowed money**, enter the lender, amount, date, and an optional note. The received amount increases the available balance but is not counted as earned income. Record partial repayments or mark the borrowing **Paid**; repayments reduce the available balance and the amount you still owe. The borrowing and repayment remain in your transaction history, and can be undone/redone.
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
