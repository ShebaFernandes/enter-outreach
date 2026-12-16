# First working milestone — learning and review guide

## What is running

Review app: http://127.0.0.1:59738/
Backend: http://127.0.0.1:8001/
Admin: http://127.0.0.1:8001/admin/
API docs: http://127.0.0.1:8001/api/v1/docs/
OpenAPI: http://127.0.0.1:8001/api/v1/schema/

Use `demo.bd` for the BD workspace, or `demo.manager` for administrator review. Generated passwords are stored only in the ignored `.env.demo` file in the project root. Open that file locally and copy the matching password; do not commit or share it. Admin and API documentation require sign-in. On the backend host, sign in through Admin using demo.manager before opening docs. BD users do not have Admin access.

This milestone is a lead-management foundation, not the full outreach MVP. Email metrics display a dash because sending, replies and conversions are not implemented. Campaigns, Email Studio and Inbox explain their upcoming functionality. Settings reports safe local defaults; it is not yet a configuration editor.

## Review in five minutes

1. Open the review URL and sign in as demo.bd.
2. Confirm six fictional companies, dashboard counts and evidence-based lead scores.
3. Search `Orbit`, filter statuses and sort by score.
4. Open a company row, recalculate its score, or move its lead through an allowed status. Changes are saved in PostgreSQL and audited.
5. Add a fictional company with a domain such as `review-demo.example` and a fictional contact. Try the same domain again to see duplicate prevention.
6. Sign out and back in to confirm records persist. Use the API docs for evidence/signals management, administrator verification and lead assignment. Those administration controls do not yet have React forms.

No emails can be sent from this milestone. All example domains use `.example`.

## How the backend works

`accounts` owns the custom User with BD/administrator roles, session login, logout and current-user APIs. The custom model was configured before the first migration, avoiding a difficult user-table replacement later.

`crm` owns the eight remaining business models and their API. There are no empty future-feature apps. A Company has Contacts, Evidence and BusinessSignals. Each signal references one evidence record from the same company. A Lead points to its company, optional contact and owner. LeadStatusHistory records status changes; AuditEvent records successful business actions and login/logout without passwords or email body snapshots.

```mermaid
erDiagram
    User ||--o{ Company : owns
    Company ||--o{ Contact : has
    Company ||--o{ Evidence : has
    Company ||--o{ BusinessSignal : has
    Evidence ||--o{ BusinessSignal : supports
    Company ||--o| Lead : has
    Contact o|--o{ Lead : primary_contact
    User ||--o{ Lead : owns
    Lead ||--o{ LeadStatusHistory : records
    User ||--o{ LeadStatusHistory : changes
    User ||--o{ AuditEvent : performs
```

A request flows like this: browser → URL router → view → permissions/scoped query → serializer → service → database → JSON response. A serializer checks input and turns records into JSON. A view chooses the action. A service makes the business change, such as changing status and recording history together. A selector is a small query helper that limits data to the user. A permission class determines who may perform an action. Database constraints provide a final duplicate/valid-state barrier.

For example, changing a status first looks up a lead inside the current user's scope. The service locks its company and lead, validates the allowed transition, updates status, and records history and audit in one transaction. If anything fails, that transaction rolls back. Assignment is administrator-only and transfers the company with its lead, so related records do not remain visible to the previous BD owner.

Login creates an opaque session cookie, marked HttpOnly so browser scripts cannot read it. The browser sends it on later requests. A second CSRF token must accompany every unsafe request, including login; this prevents another website from making changes using your session. The frontend fetches a fresh token before mutations, including after login rotation. Only the exact local frontend origin is trusted. There is no broad CORS allowance and no authentication token in localStorage.

Domain normalization makes `https://www.orbit.example/jobs` and `orbit.example` the same company key. Contacts have case-insensitive per-company email uniqueness. The API also checks contact/company and evidence/company relationships. A missing company domain is allowed through the detailed company API, but quick-create requires one for reliable duplicate checking.

Scoring v1: funding 25, niche hiring 25, long-open role 20, leadership 15, India expansion 25, reactivation 30, talent 15. Only administrator-verified evidence counts; each signal type counts once, highest eligible weight wins, total capped at 100. Facts up to 30 days old get full weight; 31–90 days get half (rounded down); older facts get zero. Both evidence and signal age matter. Talent signals need a current fictional consent reference; the MVP does not store real candidate information. Rescoring is explicit, so scores can become stale until recalculated. Scores are rules, not a proven conversion predictor.

## Endpoints

All paths below start `/api/v1/` and end in `/`. Authentication is required except CSRF bootstrap, login and health. Lists are paginated (25 default, maximum 100), searchable and sortable by allowlisted fields.

| Path | Methods and purpose |
|---|---|
| auth/csrf, auth/me | GET token/current user |
| auth/login, auth/logout | POST session actions |
| dashboard | GET scoped counts and disabled integration status |
| companies, contacts, evidence, signals, leads | GET lists, POST create |
| companies/{id}, contacts/{id}, evidence/{id}, signals/{id}, leads/{id} | GET, PUT, PATCH scoped details; deletion intentionally unavailable |
| leads/quick-create | POST company/contact/lead atomically |
| leads/{id}/assign | POST owner id; administrator only |
| leads/{id}/transition | POST status and reason |
| leads/{id}/rescore | POST deterministic score recalculation |
| leads/{id}/history | GET paginated status history |
| audit-events, audit-events/{id} | GET administrator-only audit records |
| health/live, health/ready | GET process/database-table checks |
| schema, docs | Authenticated OpenAPI JSON and local documentation page |

Query examples: `leads/?search=orbit&status=qualified&ordering=-score&page=1`, `contacts/?company=<uuid>`, `evidence/?verification_status=verified`, `signals/?kind=niche_hiring`. Filters always apply after ownership scope. IDs outside that scope return 404. Company filters: owner/country/sector; lead filters: company/owner/status; signals: company/kind/evidence__verification_status. UUID relation filters reject malformed values. Unknown query parameters are ignored.

## Files and startup

```text
backend/
  config/          settings and routes
  accounts/        custom user, auth APIs and user admin
  crm/             models, serializers, views, services, selectors, permissions
    migrations/    schema history
    tests/         focused PostgreSQL tests
    management/commands/seed_demo.py
frontend/
  src/main.tsx     compact React workspace
  src/style.css    responsive neutral ENTER styling
  vite.config.ts   local API proxy
scripts/           database check, OpenAPI generation, HTTP smoke check
 docs/             plan, guide, OpenAPI contract
```

From the project root, in one terminal:

```sh
backend/.venv/bin/python backend/manage.py runserver 127.0.0.1:8001
```

In another terminal:

```sh
cd frontend
npm run dev
```

The default frontend port is 5173. It was occupied during this session, so the current review uses 59738. To reuse that port explicitly: `npm run dev -- --port 59738`. If selecting another port, set `DJANGO_CSRF_TRUSTED_ORIGINS` in `.env` to its exact origin and restart Django. Never disable CSRF to work around an origin error.

To initialize a fresh copy, configure `.env` from `.env.example`, install requirements, start only this project's Compose database, run `manage.py migrate`, then `manage.py seed_demo`. The seed command is idempotent and does not reset existing account passwords. Do not use real contacts. The settings explicitly reject another database host/name/port and never fall back to SQLite.

## Verification and limitations

Observed PostgreSQL: enter-outreach-db running/healthy; authenticated Django connection to enter_outreach on 127.0.0.1:5434, PostgreSQL 16.16. All initial migrations applied successfully. The custom user is in accounts/0001_initial.

Final focused run: **18 tests passed in 0.699 seconds** on isolated PostgreSQL `test_enter_outreach_phase1`, created and destroyed by Django. Covers migrations, constraints, duplicate domains/contacts, login/logout/session/CSRF, anonymous denial, BD isolation through lists/details/actions/relations, administrator assignment, verified scoring and freshness, transitions/history/audit, API validation, quick creation, dashboard, schema and health. Command:

```sh
backend/.venv/bin/python backend/manage.py test crm --noinput --verbosity 1
```

`makemigrations --check --dry-run`: no changes detected. `manage.py check`: no issues. `pip check`: no broken requirements. TypeScript + Vite build passes. Runtime npm audit reports 0 vulnerabilities; this is not a comprehensive security audit. HTTP smoke through the live React proxy passes CSRF login, session/current-user, dashboard, lead list and OpenAPI. Browser opening verifies the login page; authenticated UI interaction has not been automated end-to-end.

Django 5.2.20 and DRF 3.18.3 were checked against [Django package metadata](https://pypi.org/pypi/Django/5.2.20/json) and [DRF package metadata](https://pypi.org/pypi/djangorestframework/3.18.3/json). Their declared requirements support the installed Python 3.14 series and Django 5.2 respectively; local dependency checks and tests pass. Other Python pins remain unchanged. Frontend exact resolved versions are in package-lock.json; `npm ls --depth=0` reports React/React DOM 19.3.1, TypeScript 5.9.3 and Vite 7.3.8.

Security: .env and .env.demo are ignored and have owner-only file permissions; old hard-coded Django secret rotated. A pattern scan of all reachable Git commits found the old literal Django development secret in initial commit 769af0b. No environment credential file was tracked. This was a targeted scan, not a guarantee against all possible secret formats. History was preserved; do not reuse that old key. Business Admin screens are read-only to avoid bypassing services, while user administration is for trusted superusers. Audit/history are read-only through HTTP/Admin, not tamper-proof against the database owner. Model relationship validation belongs to the API/services; unrestricted shell/SQL writes can bypass application rules. Local HTTP uses development cookies; HTTPS, production settings, backups and deployment review are not completed.

CSV import, editing forms for evidence/contacts/signals, campaign workflows, AI drafting, approvals, OAuth encryption, sending limits, scheduler, unsubscribe and reply cancellation remain future work. Their safeguards must be implemented and tested before any send feature is enabled. No live Gmail, Gemini, discovery source, paid calls, recruiter-system access or production deployment occurred. Stop here for manager review before the next milestone.
