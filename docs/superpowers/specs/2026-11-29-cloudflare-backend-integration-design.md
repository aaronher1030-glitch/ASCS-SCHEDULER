# Cloudflare Pages + Render + Neon Backend Integration Design

**Date:** 2026-11-29
**Status:** Proposed for review
**Scope:** Connect the existing SCAS FastAPI/OR-Tools backend to the live Cloudflare Pages frontend using free-tier external hosting.

## 1. Goal

Make the deployed frontend at `https://aquinianschedule.pages.dev` usable with persistent backend data, authentication, scheduling, evaluation, conflict reporting, and exports. The backend remains a normal Python service so native OR-Tools and PostgreSQL dependencies continue to work.

## 2. Constraints and Accepted Trade-offs

- Do not upgrade Cloudflare or enable Cloudflare Containers.
- Use Cloudflare Pages for the frontend, Render for the API, and Neon for PostgreSQL.
- Use a generated strong initial administrator password. Do not commit or log the password or JWT secret.
- Seed the official BSANHS demo dataset and one administrator for the `default-tenant` school.
- Render's free web service may sleep after inactivity. The first request after sleep may be slow.
- Render's filesystem is ephemeral. Persistent state belongs in Neon, not local files.
- Existing solver and evaluation jobs run in process. A Render restart can interrupt an active job; the user may need to resubmit it.
- No custom domain, durable job queue, or paid infrastructure is included.

## 3. Chosen Architecture

```text
Browser
  |  HTTPS + JWT
  v
Cloudflare Pages (static Next.js export)
  |  NEXT_PUBLIC_API_URL baked in at build time
  v
Render Docker web service (FastAPI + OR-Tools)
  |  SQLAlchemy over PostgreSQL
  v
Neon PostgreSQL
```

The browser calls Render directly. Cloudflare does not proxy API requests. FastAPI CORS allows only the production Pages origin and local development origins.

## 4. Component Responsibilities

### 4.1 Cloudflare Pages

- Continue serving the existing static export from `saas_frontend/out`.
- Read the API origin from `NEXT_PUBLIC_API_URL` at build time.
- Store the authenticated user's `tenant_id` with the existing local user record.
- Send that tenant ID in API requests instead of maintaining inconsistent hardcoded values.
- Hide account registration in the production build.

### 4.2 Render API

- Run the existing FastAPI application in a slim production Docker image.
- Validate production configuration before accepting traffic.
- Run Alembic migrations before starting Uvicorn.
- Use one Uvicorn process because the selected free service has limited memory and current background jobs are process-local.
- Keep `/health` available for Render's health check.
- Do not mount the static frontend in the production API container.

### 4.3 Neon PostgreSQL

- Provide persistent PostgreSQL storage through `DATABASE_URL`.
- Require SSL through the Neon connection string.
- Store all tenant-scoped records under `default-tenant` for the initial demo.
- Remain independent of Render restarts and deployments.

## 5. Production Configuration

### 5.1 Render environment

| Variable | Requirement |
| --- | --- |
| `ENVIRONMENT` | `production` |
| `DATABASE_URL` | Required Neon PostgreSQL connection string |
| `SECRET_KEY` | Required long random value; no insecure production fallback |
| `CORS_ORIGINS` | `https://aquinianschedule.pages.dev` plus any explicitly enabled local origins |
| `ALLOW_REGISTRATION` | `false` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Optional; default remains 480 minutes |
| `PORT` | Supplied by Render; Uvicorn binds to it |

Startup fails with a clear error if `ENVIRONMENT=production` and `DATABASE_URL` or `SECRET_KEY` is missing, or if `SECRET_KEY` equals the known development fallback.

### 5.2 Frontend build environment

| Variable | Requirement |
| --- | --- |
| `NEXT_PUBLIC_API_URL` | Exact Render service origin, with no trailing slash |
| `NEXT_PUBLIC_ALLOW_REGISTRATION` | `false` for the live deployment |

The frontend must be rebuilt and redeployed after the Render URL is known because Next.js embeds these values during static export.

## 6. Authentication and Tenant Design

- The initial administrator username is `admin@deped.gov.ph`.
- The initial password is generated during the one-time bootstrap and shown to the user once. It is passed to the bootstrap through an environment variable, not a command-line argument or source file.
- `SECRET_KEY` is generated independently and stored only in Render's environment configuration.
- When `ALLOW_REGISTRATION=false`, `/api/v1/auth/register` returns `403` and the production login page does not render a Create Account tab.
- If registration is explicitly enabled later, the server must ignore client-supplied administrator roles and foreign tenant IDs. New public accounts are viewers in `default-tenant`.
- The token response includes `tenant_id`. The frontend stores it in `ascs_user` and uses a shared tenant accessor for build, evaluation, management, and report requests.
- `require_tenant_access` removes the unconditional `default-tenant` bypass. A non-superuser may access only their own tenant. The existing `admin` tenant retains cross-tenant access.
- Protected data, mutation, import, AI, evaluation, and report routes require an authenticated user with an allowed role. Public routes are limited to health, login, static demo metadata/presets, and registration only when explicitly enabled.
- Report queries use the authenticated tenant rather than trusting an arbitrary query value.

## 7. Database Startup and One-Time Bootstrap

### 7.1 Normal startup

1. Validate required production environment variables.
2. Run `alembic upgrade head`.
3. Start Uvicorn on Render's assigned port.
4. Do not run `Base.metadata.create_all` or desktop schema synchronization in production.

SQLite table creation and schema synchronization remain available for local development.

### 7.2 One-time bootstrap

A production bootstrap command is run locally against Neon after the API is deployed and migrations succeed. It:

1. Refuses to run if the administrator already exists.
2. Requires `DATABASE_URL`, `BOOTSTRAP_ADMIN_USERNAME`, `BOOTSTRAP_ADMIN_PASSWORD`, and `BOOTSTRAP_TENANT_ID`.
3. Creates the administrator with the generated password and `default-tenant`.
4. Seeds the official BSANHS Grade 10 demo dataset for that tenant.
5. Prints non-secret counts and the username, never the password.

The existing local `create_test_user.py` may retain its development behavior, but it is not used for production and must not be invoked with `clear_existing=True` against Neon after the user begins editing data.

## 8. Production Image

- Add a production-only requirements file containing FastAPI, Uvicorn, SQLAlchemy, Alembic, PostgreSQL driver, authentication packages, OR-Tools, and export libraries.
- Exclude Streamlit, streamlit-aggrid, pytest, and httpx from the production image.
- Keep the existing full requirements file for local development and tests.
- Use a Docker startup command that runs migrations and then executes Uvicorn.
- Do not copy the frontend export or local database files into the API image.

## 9. Request and Error Behavior

- Browser requests use HTTPS and the `Authorization: Bearer <token>` header.
- Missing, invalid, or expired tokens return `401`.
- Disallowed roles and tenant mismatches return `403`.
- Missing records return `404`.
- Validation failures return `422`; controlled business failures return `400`.
- Database and solver failures return a controlled `500` response without exposing connection strings or secrets.
- CORS preflight requests succeed only for configured origins.
- A sleeping Render instance may delay the first request. The frontend retains its existing loading and error states; no retry queue is added.

## 10. Deployment Sequence

1. Confirm the existing Cloudflare Pages deployment remains available.
2. Create or select the Neon free PostgreSQL project and obtain its connection string.
3. Generate the Render `SECRET_KEY` and the one-time administrator password.
4. Deploy the backend to Render with the production environment variables.
5. Confirm migrations and `/health` succeed.
6. Run the one-time bootstrap against Neon and verify non-secret seed counts.
7. Rebuild the frontend with the Render origin and registration disabled.
8. Deploy the new export to the existing `aquinianschedule` Pages project.
9. Verify CORS, authentication, tenant enforcement, and core workflows against the live URLs.
10. Provide the administrator username and generated password to the user once.

## 11. Verification and Acceptance Criteria

### 11.1 Automated checks

- Existing backend tests pass.
- New tests prove production startup rejects missing or fallback secrets.
- New tests prove registration is disabled when configured and cannot grant admin when enabled.
- New tests prove cross-tenant access is rejected and the token response includes `tenant_id`.
- Report and import routes reject unauthenticated requests.
- Alembic upgrades succeed on PostgreSQL.
- Frontend production build and TypeScript checks succeed.

### 11.2 Live checks

- `https://aquinianschedule.pages.dev` continues to load.
- Render `/health` returns `200`.
- A Pages-origin CORS preflight for `/api/v1/auth/token` succeeds.
- An unauthenticated protected request returns `401`.
- Login with the generated administrator credentials succeeds.
- Dashboard metrics load from Neon.
- Faculty, room, and subject management reads and writes use `default-tenant`.
- A build job can be created and polled to completion.
- Any solver output saved during verification passes the DepEd curriculum/schedule verifier first.
- Conflicts, evaluation, and report endpoints respond without cross-tenant access.
- The production login page does not offer public registration.
- No secret, password, database file, or local environment file is committed.

## 12. Rollback and Recovery

- Keep the previous Cloudflare Pages deployment available until live verification passes.
- Render can be rolled back to its previous service version without changing Neon data.
- Neon data is not deleted during frontend rollback.
- Schema changes must be additive and tested before production. A Neon backup or branch is created before running production migrations.
- If bootstrap partially fails, inspect the database before rerunning; never use a destructive reseed against a populated production tenant.

## 13. Out of Scope

- Cloudflare Containers or any paid Cloudflare plan.
- Worker/Pyodide rewrites of FastAPI or OR-Tools.
- D1 as a PostgreSQL replacement.
- Durable queues, multiple Render workers, or guaranteed completion of jobs across restarts.
- Custom domains, email delivery, password reset, and multi-school onboarding.
- Unrelated frontend redesign or backend refactoring.
