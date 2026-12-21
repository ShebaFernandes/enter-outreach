# Final local review — Milestone 5

Review: http://127.0.0.1:59738/ · Admin: http://127.0.0.1:8001/admin/ · API guide: http://127.0.0.1:8001/api/v1/docs/

Use the existing demo login; private credentials are in Git-ignored `.env.demo`. Global pause remains enabled. No real emails, live accounts, paid calls, DNS changes, deployment or push occurred.

## Results

`backend/.venv/bin/python backend/manage.py test accounts crm --noinput`

**126 tests passed in 7.399 seconds**, no Django system-check issues. Django created and removed isolated PostgreSQL database `test_enter_outreach_phase1`. The added combined test covers discovery/deduplication → contact → qualification/scoring → campaign → grounded draft preview → all eight merge variables → approval → paused queue → simulated sending → approved follow-up → reply classification/cancellation → meeting/conversion/dashboard. Only the test database was resumed for dispatch.

Browser review covered all seven screens: navigation, lead search/status/sorting/scoring, manual discovery, CSV preview/import, repeat discovery deduplication, campaign audience/frequency/pause/resume, draft regeneration/editing, reusable newsletter images/links/CTA, individual preview, approval invalidation/history, queue pause, interested filter, classification/outcome saves and offline DNS validation. No application defect was found in these exercised paths; this is not a claim that every possible browser/input combination was tested. The browser error/warning log was empty. Prior TypeScript/build/migration checks passed in Milestone 4; application code was unchanged here.

This milestone adds one integration test and this handoff, with fictional review records saved locally. For visual review, find **Fictional Final Review** and **Final Review · Funding**; its approved newsletter is queued and held by pause. Inbox also retains the earlier meeting/conversion, awaiting-follow-up and bounce examples.

## Original requirement checklist

| Area | Local status / boundary |
|---|---|
| Dashboard | Stored leads/sent/replies/interest/meetings/conversions; simulated versus real totals. Advanced campaign analytics and a pending-approval metric card remain outside this MVP. |
| Leads and companies | Companies/contacts/evidence, seven signal types, ownership, qualification, scoring/history, search/filtering, manual/CSV and duplicates. Administrative assignment/evidence verification use API/Admin. |
| Discovery | Manual/CSV and scheduled mock discovery work. Live company/contact adapters remain to implement. Talent research is stored; outreach stays disabled until consent safeguards are approved. |
| Campaigns | Eight requested campaign types, recipients, cadence, pause/resume, follow-up offsets. Cadence does not re-enrol/resend the same recipient. No separate custom campaign type. |
| AI intelligence | Mock contextual drafting and eight-category reply classification; gated Gemini adapters. Grounded prose uses reviewed facts. No autonomous web research synthesis or general hiring extraction; hiring context comes from evidence/user input. Usage is per draft, not a complete cost ledger/hard budget. |
| Email Studio | Eight merge variables, templates/newsletters, rich text/images/links/CTA, previews, intentional revisions and individual/bulk approval with history. |
| Gmail, Inbox, follow-ups | Mock sending/replies/bounces, IDs/history, approved 4/7/14-day follow-ups, cancellation, notifications, local conversion. Prepared OAuth/Gmail adapters require a live pilot. Meetings do not send calendar invitations. |
| Security/deliverability | Sessions/CSRF, roles/ownership, audits, encrypted tokens, suppression/unsubscribe, verification gates, limits, duplicate/retry safeguards and global pause. DNS checks inspect pasted records only. Production retention automation, external error monitoring and full security/performance review remain pending. |

## Providers and estimated costs

Prices checked 16 December 2026, USD before taxes; nothing purchased.

| Requirement | Simplest recommended starting point | Access / estimate |
|---|---|---|
| Gemini | Gemini Developer API, `gemini-3.5-flash-lite` pilot | Restricted key/model access. Listed $0.30/M input and $2.50/M output tokens: 1,000 drafts at 2,000 input + 500 billable output tokens ≈ **$1.85**, excluding classification/extra thinking/retries. Free tier has different data-use terms; obtain approval for either tier. [Pricing](https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite). |
| Gmail | Existing ENTER Google Workspace account + Gmail API | Cloud project, Web OAuth client, admin-approved scopes/account. Standard API tier $0 within quotas, plus existing mailbox licensing; external restricted-scope verification/security assessment may add cost. [API billing](https://developers.google.com/workspace/guides/quota-pricing), [scopes](https://developers.google.com/workspace/gmail/api/auth/scopes). |
| Company discovery | Crunchbase API for funding first | Licensed dataset/key, sales quote; **custom pricing**, not included merely by buying a web subscription. Does not solve all seven triggers. Other triggers initially need permitted manual/CSV evidence; reactivation needs ENTER-provided client history. [API FAQ](https://support.crunchbase.com/hc/en-us/articles/32319290128019-Crunchbase-API-FAQ). |
| Decision-makers | Apollo people search/enrichment | Workspace/work email, API key and endpoint entitlement. About **100 credits for 100 standard demographic/email enrichments** returning chargeable data, excluding phones/waterfalls/search charges. Subscription dollar price depends on plan; confirm before purchase. [Access](https://knowledge.apollo.io/hc/en-us/articles/4416173158541-Automate-Your-GTM-with-Apollo-API), [credits](https://docs.apollo.io/docs/api-pricing). |
| Verification | Hunter Email Verifier | Private API key. Shared pool: 0.5 credit per chargeable check; free plan 50 credits/month (up to 100 such checks if otherwise unused). Displayed Starter $34/month billed $408 yearly. Confirm selected plan/API entitlement. Apollo validation can avoid another vendor but is currently beta and requires unified credits. [Hunter API](https://hunter.io/api-documentation), [plans](https://hunter.io/pricing), [Apollo beta](https://docs.apollo.io/reference/validate-emails-and-phone-numbers). |
| Deliverability | Workspace Admin + read-only DNS/header checks | No separate checker subscription required; IT time and existing Workspace license. No verification service guarantees inbox placement. [Sender guidance](https://support.google.com/a/answer/81126). |

## Activation sequence — only after separate approval

1. **Gemini:** approve data use/model/budget; privately set `GEMINI_API_KEY`, `GEMINI_MODEL`, `AI_PROVIDER=gemini` in `.env`. Set server `GEMINI_USAGE_APPROVED=True`; use `REPLY_AI_PROVIDER='gemini'` only with classification approval. Restart Django and the existing scheduler. Test fictional inputs, schema/grounding/fallback and actual usage. Set provider-side quotas/monitoring; the app has no aggregate hard billing cap.
2. **Data providers:** approve license/credit budget; obtain keys privately. Implement the small missing Crunchbase/Apollo/Hunter adapters and tests, map provider IDs/source URLs/evidence/dates and verification status/provider/timestamp, preserve ownership/deduplication. Test limited approved records before switching from mock. Keys alone do not activate these integrations; never treat mock verification as genuine.
3. **Gmail connection:** create a separate Cloud project, enable Gmail API and configure consent/audience/test users or internal access. Create a Web OAuth client with redirect `http://127.0.0.1:8001/api/v1/email-accounts/oauth/callback/`. Request `gmail.send` and `gmail.readonly`; obtain Workspace admin approval and applicable Google verification. Set `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`, `GOOGLE_OAUTH_REDIRECT_URI`, `ENTER_ALLOWED_EMAIL_DOMAINS`, `OUTREACH_FRONTEND_BASE_URL` privately; retain/back up `OUTREACH_TOKEN_ENCRYPTION_KEY`. After account-connection approval set only `GMAIL_LIVE_CONNECTION_APPROVED=True`, restart services and connect the approved account in Settings. Keep both send flags false and pause true; validate identity/token refresh/reply polling.
4. **Pre-send prerequisites:** wire genuine recent verification; arrange a separately approved recipient-accessible HTTPS unsubscribe endpoint and set `OUTREACH_PUBLIC_BASE_URL`. Loopback links cannot serve external recipients. Have ENTER's administrator inspect SPF/DKIM/DMARC and approve any necessary changes separately; confirm real message-header alignment during the later approved pilot. Do not modify DNS now.
5. **Sending:** obtain separate real-send approval for named pilot recipients. Set server `REAL_EMAIL_SENDING_APPROVED=True` and `EMAIL_SEND_ENABLED=True`, restart, choose the authorized sender and low limits, review/approve content. Only the administrator resumes the ready pilot. Validate actual send/reply/bounce/unsubscribe/reconciliation and live UI labels before expanding. Gmail polling is bounded to 100 application threads and 50 recent bounce candidates; higher volume needs pagination. Uncertain sends remain blocked for reconciliation, never blindly resent.

The existing [Milestone 4 guide](milestone-4-review.md) contains the detailed OAuth/DNS prerequisites and scheduler restart command. No production readiness is claimed.

## Git readiness

The reviewed implementation is prepared on `codex/reviewed-implementation` as a clean root commit, excluding the original secret-bearing commit from its ancestry. The old development SECRET_KEY is confirmed different from the active private key; no fallback to the retired key is configured. Current candidate files were checked against actual local credentials and recognizable token/private-key patterns, without displaying credential values. `.env`/`.env.demo`, environments, dependencies and build outputs are excluded; local credential files have permission 600. This is not an exhaustive security audit.

A read-only remote check confirmed GitHub `main` still points to original commit `769af0b`, containing the retired development key. Original local `main` and its remote reference are preserved. The clean implementation commit does not erase that existing GitHub history: replacing/removing the remote history needs separate explicit approval and coordination with anyone holding a clone. Do not merge the old history into the clean branch or reuse the exposed key. No push or remote change was performed. The active app remains paused with real sending disabled.
