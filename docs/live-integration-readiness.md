# Live integration readiness — approved pilot

Local review: http://127.0.0.1:59738/ → Email Studio. Live Gemini drafting is now enabled under the approved pilot limits. No new paid drafts were generated during activation. Gmail remains connected, but sending is disabled and global pause is on. Reply classification remains mock. No subscriptions, deployment or push.

## Gemini inside Email Studio

The improved prompt selects a tone and relevant verified evidence; Python assembles the factual prose. This deliberately avoids unrestricted model-written company claims. The email leads with the reviewed opportunity, removes repetitive hiring sentences and uses one gentle CTA. Unverified hiring notes are not sent to Gemini or inserted into AI-generated prose; manual template merge remains available for explicitly provided context. Every draft remains pending human approval.

Previews never call Gemini. Live generation and regeneration require one recipient and an explicit paid-request confirmation. Paid bulk generation is blocked server-side, including direct API requests. Templates/mock bulk generation remain available. Discovery/Campaign shortcuts cannot silently spend: use the confirmed Email Studio action for a live draft.

One small `AIUsage` table inside the existing CRM stores reservations, tokens, estimated cost and status, without prompts, email bodies or keys. This is necessary to count failed requests and repeated revisions, rather than losing their usage when a draft fails. Daily/monthly limits are global to the application; the minimum interval is per user. Concurrent requests reserve budget under the existing database lock. A crash or unknown usage retains the full reservation until reviewed; it is never automatically released or retried. Token usage is recorded even when the returned draft is rejected as invalid. The ledger starts with this implementation; earlier isolated tests and calls outside this app are not included.

Prepared `.env` settings (also in `.env.example`):

```dotenv
AI_PROVIDER=gemini
GEMINI_DAILY_REQUEST_LIMIT=10
GEMINI_MONTHLY_REQUEST_LIMIT=100
GEMINI_DAILY_BUDGET_USD=0.05
GEMINI_MONTHLY_BUDGET_USD=0.50
GEMINI_MAX_REQUEST_COST_USD=0.005
GEMINI_MIN_INTERVAL_SECONDS=60
GEMINI_MAX_INPUT_TOKENS=6000
GEMINI_MAX_OUTPUT_TOKENS=500
GEMINI_INPUT_USD_PER_MILLION=0.30
GEMINI_OUTPUT_USD_PER_MILLION=2.50
```

The conservative reservation is US$0.00305/request at these rates; it must fit the US$0.005 per-request setting and remaining daily/monthly budgets. Input limits use a conservative byte estimate plus overhead, without another token-count API call. Periods reset in Asia/Kolkata. Successful estimates include input, output and thinking tokens. Costs are estimates, not invoices or a Google billing-account spending cap; keep provider-side monitoring and update rates when changing model/pricing.

Activated after approval: `.env` `AI_PROVIDER=gemini` and `DISCOVERY_PROVIDER=live`; `GEMINI_USAGE_APPROVED=True` in `backend/config/settings.py`. Django and the existing scheduler were restarted. Confirm one recipient in Email Studio before each paid request. Keep `REPLY_AI_PROVIDER='mock'`, `EMAIL_SEND_ENABLED=False`, `REAL_EMAIL_SENDING_APPROVED=False` and global pause enabled. Activation does not send any email. Existing approved drafts were preserved.

Validation: **148 PostgreSQL tests passed in 13.694 seconds**, followed by **22 focused tests in 5.100 seconds**, isolated test database created/removed, mocked external transports; React TypeScript/Vite build passed. Migrations `0006_aiusage` and `0007_businesssignal_first_seen_at_and_more` applied locally. No further paid API requests were needed.

## Simplest real-data choices

Start with **GDELT for news-based opportunities** and **public Greenhouse job boards for hiring**, using the existing scheduler. This is two sources with distinct purposes, not five subscriptions. The real adapters are connected. The pilot uses Together AI, Scale AI and Databricks, with at most five relevant jobs per company and 15 GDELT article candidates. One manual run per hour is allowed; the existing scheduler is enabled daily for `demo.bd`. The first live run imported 15 Greenhouse hiring signals across the three companies, with zero contacts invented. GDELT returned HTTP 429; this is visible in Discovery, with no retry or mock fallback. Funding/leadership/expansion news ingestion is implemented but not yet verified against a successful live GDELT response. Missing contacts stay blank; manual/CSV entry can subsequently link a researched contact without duplicating the company/signal.

| Trigger | Free starting source / limitations |
|---|---|
| Funding | GDELT news URLs/headlines, confirmed against the original announcement. SEC EDGAR Form D is an optional US-only supplement; offerings/amount offered are not proof that a startup raised that amount. Quarterly datasets are unsuitable for daily detection; filings/RSS are the timely option. |
| Active niche hiring | Public Greenhouse Job Board GET API; start with an approved list of company board tokens and AI/engineering keywords. Lever public postings can follow later. No private ATS/recruiter database access. |
| Vacancy open 30+ days | Track the same posting ID as continuously present for 30 days, or a reliable publication date plus a current-open check. Greenhouse `updated_at` is not a posting date. A long-open role is not proof of hiring difficulty. |
| Leadership appointments | GDELT or permitted company-owned news/RSS. A CTO vacancy does not prove a new CTO appointment. Human verification against an appointment announcement is required. |
| US → India expansion | GDELT/company announcements explicitly describing expansion, with the company's US base separately verified. An India job alone is only a possible signal, not proof of expansion. |

[GDELT](https://gdeltproject.org/about.html#termsofuse) permits commercial use of its datasets without a fee, with attribution/link. Its [DOC API](https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/) needs no paid subscription. Use small scheduled queries and store metadata, source URLs and detection dates; publisher article rights still apply. Do not scrape restricted/paywalled articles. News matches enter as unverified until the evidence/company identity is reviewed; keyword matching is not factual verification. There is no guarantee of complete coverage.

[Greenhouse API](https://docs.greenhouse.io/job-board.html) public job GET requests need no API key; respect throttling and the company's permitted use. The three pilot board tokens are configured in Django settings; no key is needed. Public job data remains unverified until administrator review. Closed postings are excluded from AI evidence/scoring; changed job text loses evidence verification. Long-open status requires a local 30-day observation period and resets after closure/reappearance or a long observation gap. [Lever](https://github.com/lever/postings-api/blob/master/README.md) similarly exposes published postings by known company site name. Both are company-board feeds, not a global company search engine.

If broader job-based company discovery is worth a provider account, **TheirStack** is the simplest optional replacement for managing many board tokens: free **350 credits/month**, then **US$19/month for 1,500 credits**, with one credit per job and repeated API results charged again. Set up an account/API key and approve the credit cap before connecting. It does not establish CTO appointments or confirmed expansion just from job ads. [Pricing](https://theirstack.com/en/pricing). Funding-specific licensed providers such as Crunchbase remain optional custom-quote subscriptions, not necessary for the free pilot.

## Contacts and verification

Use **Hunter** for both company-domain contacts/named-person Email Finder and Email Verifier, avoiding another subscription initially. Check returned title/seniority manually; coverage is incomplete and an email match is not proof of decision-making authority. Manual setup: create the account, obtain a private API key, approve data use and a credit limit, and select only appropriate business contacts. No provider key or account has been connected here.

Hunter currently lists **50 free credits/month**; Email Finder costs one credit per found address and Email Verifier 0.5 per chargeable check. Shared free credits could cover 25 found contacts plus 50 separate verifications, subject to endpoint/plan entitlements. Starter is advertised at **US$34/month billed US$408 yearly**; API-only plans use different credit pools. Confirm the selected plan before buying. Accept-all/unknown addresses must not be treated as genuinely verified. [API requirements](https://help.hunter.io/en/articles/1970956-hunter-api), [pricing](https://hunter.io/pricing).

Recommended order after review: approve guarded Gemini drafting → connect one free discovery source at a time → approve Hunter credentials/credits → verify sample evidence/contacts. Real email sending needs its own later approval and deliverability/unsubscribe prerequisites.

## Exact manual key setup for optional free providers

**TheirStack:** (1) Sign up/sign in at https://app.theirstack.com and keep the Free plan; do not subscribe or enable an upgrade. (2) Open https://app.theirstack.com/settings/api-key and obtain an API key. (3) Store it only in the private root `.env` as `THEIRSTACK_API_KEY=...`. (4) Confirm the account shows the 350-credit monthly free allowance and tell us the key is configured, without pasting it into chat. The adapter is not enabled by merely adding the key. Start with a tiny job-search result limit and a credit cap when connecting; API authentication uses a Bearer header.

**Hunter:** (1) Create/sign into a Free account at https://hunter.io. (2) Open https://hunter.io/api-keys (Account → API) and obtain/create a key. (3) Privately store `HUNTER_API_KEY=...` in root `.env`. (4) Confirm the 50-credit free balance and permitted business-data use, then tell us it is configured without sharing the key. No Hunter lookups run until the adapter and credit cap are approved/configured; adding the key alone does not activate it. Use an API-key header rather than a URL query parameter so the key cannot appear in request URLs/logs.

GDELT and public Greenhouse GET endpoints need no signup, billing account or API key. Publisher rights still apply to news article content; this integration stores headline metadata and original URLs only. TheirStack/Hunter subscriptions, paid overages and account purchases remain unapproved.
