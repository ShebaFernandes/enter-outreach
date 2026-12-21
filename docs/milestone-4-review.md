# Milestone 4 — review and activation checklist

**Review URL:** http://127.0.0.1:59738/ — refresh your existing tab. Existing demo credentials remain in the private, Git-ignored `.env.demo` file.

## Review in five minutes

1. Sign in as `demo.bd`. Open **Inbox** and find the three companies in **Milestone 4 demo · Simulated conversations**: a meeting/conversion, a conversation with upcoming follow-ups, and a permanent bounce. All messages are labelled simulated.
2. Open a conversation to inspect message/thread IDs, replies, classification, cancellation and attempt history. Correct a classification or add a simulated reply/bounce. Corrections never remove suppression or restart cancelled follow-ups.
3. Open an upcoming follow-up in **Email Studio**. It needs its own approval and explicit queueing; its scheduled date and the global pause still apply. Bulk queueing is available for selected approved drafts.
4. In **Settings**, review the mock mailbox, account/global limits, suppression list and supplied-record DNS checks. Global pause is currently **enabled**. Any BD member can pause; sign in as `demo.manager` to resume simulation. No real sending is enabled.
5. Return to **Dashboard** to see stored sent/reply/interest/meeting/conversion records, split into simulated and real activity. Real activity is zero. Meeting/conversion actions create local records, not calendar invitations or recruiter-platform changes.

The existing scheduler runs discovery and delivery jobs every 30 seconds, with reply polling every five minutes. If restarting later, run `backend/.venv/bin/python backend/manage.py run_discovery_scheduler --watch --interval 30` from the project root. Django uses port 8001; React uses port 59738 for this review. Do not start a duplicate watcher.

## Completed and verified

Encrypted account credentials; gated OAuth/Gmail adapters; individual/bulk approval-gated queue; immutable send snapshots and tracking IDs; bounded retries for known rejections; ambiguous-result reconciliation without resending; daily limits and cross-campaign cooldown; approved follow-up drafts at configured offsets; reply/bounce/unsubscribe cancellation; central suppression; signed unsubscribe action; eight reply categories and manual history; BD notifications; two-panel Inbox; local meeting/conversion tracking; stored dashboard metrics; offline SPF/DKIM/DMARC checks.

**125 PostgreSQL tests passed in 8.275 seconds**, including all earlier milestone tests. The isolated test database was created and removed by Django. TypeScript/Vite build, dependency compatibility checks, migration drift checks and the complete local HTTP simulation passed. PostgreSQL 16.16 connectivity was verified. The HTTP simulation left three fictional conversations and three awaiting-approval follow-ups, then restored pause/limit settings.

## Known limitations

- Real Gmail and Gemini have not been connected or tested live. The real email-verification provider is an interface awaiting vendor selection/implementation; mock verification is not deliverability verification.
- DNS checks inspect pasted TXT values only. They do not query/change DNS, validate signatures or prove alignment.
- Gmail polling is a bounded pilot implementation: 100 application threads and 50 recent bounce candidates per sync. It holds live processing when its thread limit is exceeded; broader use needs pagination. There are no push notifications or production operations setup.
- A provider request already submitted cannot be recalled. Uncertain sends reserve capacity and remain blocked until reconciled; an empty reconciliation result never triggers a resend. Permanent failures are not blindly retried.
- Disconnect clears local tokens; revoke the app separately in Google Account security when retiring its Google authorization. No resubscription/unsuppression workflow is exposed.
- Authenticated rich-text/Inbox interactions still need your visual review; automated verification covered backend/API workflows and the frontend build. No production readiness claim is made.

## Exact prerequisites and steps for real Gmail later

**These are future instructions, not authorization to activate anything now.**

1. Obtain separate approval for connecting named ENTER Workspace accounts. Choose a separate outreach Google Cloud project; enable the Gmail API. Have the Workspace administrator approve the OAuth app/audience and any Google verification/security assessment required for its scopes. Internal versus external/testing configuration depends on ENTER's organization. [Google scope requirements](https://developers.google.com/workspace/gmail/api/auth/scopes).
2. Create an OAuth **Web application** client. Register this exact local redirect URI: `http://127.0.0.1:8001/api/v1/email-accounts/oauth/callback/`. Use the same host consistently. Configure authorized test users where applicable. Request only `gmail.send` and `gmail.readonly`; the app uses offline access, PKCE and session-bound state. [Google web-server flow](https://developers.google.com/identity/protocols/oauth2/web-server).
3. Privately configure `.env`: `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`, `GOOGLE_OAUTH_REDIRECT_URI`, `ENTER_ALLOWED_EMAIL_DOMAINS` (explicit ENTER domain allowlist), and `OUTREACH_FRONTEND_BASE_URL=http://127.0.0.1:59738`. Retain/back up `OUTREACH_TOKEN_ENCRYPTION_KEY` outside Git; losing it makes stored tokens unreadable. Do not replace it casually.
4. After connection approval, change only `GMAIL_LIVE_CONNECTION_APPROVED=True` in server settings and restart Django/the worker. Keep `REAL_EMAIL_SENDING_APPROVED=False` and `EMAIL_SEND_ENABLED=False`. In Settings, connect the approved ENTER account through Google consent, then test reply sync using an authorized pilot mailbox. Verify identity, scopes, refresh behavior and applicable Google test-mode token restrictions.
5. Before any real-send approval: select and implement an approved real verification provider; record genuine verification status, provider and timestamp. Real queueing requires recent verification, not mock labels. Arrange an approved, recipient-accessible **HTTPS unsubscribe endpoint** and configure `OUTREACH_PUBLIC_BASE_URL`. The current loopback address is not accessible to recipients; exposing an endpoint requires separate approval and is outside this local milestone.
6. Have ENTER's domain administrator review SPF, DKIM and DMARC. Read-only checks they can run are `dig +short TXT YOUR_DOMAIN`, `dig +short TXT SELECTOR._domainkey.YOUR_DOMAIN`, and `dig +short TXT _dmarc.YOUR_DOMAIN`. For Workspace, generate DKIM through Admin Console → Gmail → Authenticate email; review a single SPF policy covering all authorized senders and an appropriate DMARC policy/report destination. Preserve existing authorized senders/policies. Confirm actual SPF/DKIM/DMARC passes and alignment in a separately approved test message's headers. No DNS changes were made here. [Google sender guidance](https://support.google.com/a/answer/81126).
7. Only after separate **real-send approval** and the above prerequisites, set `REAL_EMAIL_SENDING_APPROVED=True` and `EMAIL_SEND_ENABLED=True`, restart services, select the authorized Gmail sender, and begin with explicitly approved pilot recipients and low limits. Keep global pause enabled until the pilot is ready. Validate sending, reply polling, bounce handling, unsubscribe and reconciliation with the real account before expanding usage. Do not deploy or push without further approval.

## Exact steps for Gemini later

1. Obtain explicit API-usage and budget approval; choose a supported model and review its current price/data handling. Create/restrict a Gemini API key in the approved project through Google AI Studio. [Official key setup](https://ai.google.dev/gemini-api/docs/api-key).
2. Store `GEMINI_API_KEY` and the selected `GEMINI_MODEL` in private `.env`. Set `AI_PROVIDER=gemini` there. After approval, change `GEMINI_USAGE_APPROVED=True` in server settings; change `REPLY_AI_PROVIDER='gemini'` only if reply-classification usage is also approved. Restart Django and the worker.
3. Run a small approved fictional-data pilot and verify structured outputs, source grounding, token usage and manual-review fallback. Per-request output limits exist; a complete aggregate billing ledger/hard spending cap is not implemented, so establish the approved pilot usage cap and monitoring before paid use. Mock mode remains the default.

No real emails, live Gmail connection, paid calls, DNS modification, production deployment, recruiter-project changes or Git push occurred. Milestone 4 stops here for review.
