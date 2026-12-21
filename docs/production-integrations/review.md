# Phase 2 — production integration configuration prepared

19 December 2026, India time. **Local preparation completed. No production deployment or credential transfer has occurred. No Phase 3 work.**

## Configuration status

| Integration | Local configuration | Production today | Prepared Phase 2 state |
| --- | --- | --- | --- |
| Hunter | Key present; documented free account endpoint returned 200 | Key absent, budget zero | Privately configure existing key in web only; usage stays locked |
| TheirStack | Key present; documented free balance endpoint returned 200 | Key absent, budget zero | Privately configure existing key in web only; usage stays locked |
| Gemini | Key and `gemini-3.5-flash-lite` model present; current model/pricing found in official documentation | Key absent; old release still uses mock mode | Configure genuine Gemini option, report unavailable until separately approved; prohibit production simulation |
| PredictLeads | Key and token present; earlier live validation preserved | Keys absent; no automatic usage | Keep credentials local and integration optional; no new request or transfer in this phase |

Credential presence does not establish model/data entitlement. Hunter and TheirStack authentication was validated only through their free account/balance endpoints. No Domain Search, Email Verifier, jobs search, generation, classification or PredictLeads endpoint was called. No account, subscription or auto-recharge setting was changed.

The local `.env` remains ignored and untracked. No values were displayed. The frontend build was scanned against actual credential values and contains none. No secrets were written to this report, the non-secret example configuration, Git or API responses.

## Account allowance checks — zero credit cost

- **Hunter:** Free plan, 50 pooled credits, 3 used, **47 remaining**, reset **17 January 2027**. Its response also presents 47 possible searches / 94 possible verifications. Those are derived views of the same pool, not separate allowances to add together. [Official account endpoint and billing reference](https://hunter.io/api-documentation/v2#account).
- **TheirStack:** 350 total credits, 10 used, **340 remaining**. The balance response does not identify a plan name, so no paid/free subscription assumption is made. [Official credit balance endpoint](https://theirstack.com/en/docs/api-reference/billing/get_billing_credit_balance_v1), [free endpoint and billing rules](https://theirstack.com/en/docs/api-reference/credits-and-metering).
- **Gemini:** no generation or model probe. Actual project billing/free-tier eligibility and access remain unconfirmed. Public pricing supports the locally configured model; this is not an account entitlement check.
- **PredictLeads:** no account/API request made because a free account endpoint was not established. Existing local key/token retained; balance not asserted.

## Existing functionality validated locally

- Hunter contact discovery, role/size/trigger ranking, 7-day result reuse, 30-day successful-verification reuse, request claims, separate verification confirmation and uncertain-request protection retain the existing implementation.
- TheirStack's existing India hiring search remains bounded to five jobs. Headquarters is checked separately from job location; US exceptions require reviewed expansion evidence. Imported evidence stays unverified until review. Existing provider budgets, claims and caching remain in force.
- Gemini retains verified-evidence drafting, structured-output validation, shared drafting/classification budget reservations, eight reply categories, authorised conversation scope, conservative suppression rules and no automatic retries or replies.
- Phase 1 reconciliation, historical sources, ownership and access controls remain intact.

## Local corrections and configuration controls

1. Production AI can be `disabled` or `gemini`; `mock` is rejected. Simulated generation/preview is blocked by the backend in production, including when a client bypasses the disabled button. Manual editing and template rendering still work.
2. The capability API and compact existing controls distinguish **AI unavailable**, **Simulated AI** (local only) and **Gemini**. Live labels require credentials, approved manual use and nonzero valid budgets. No fallback to fake Gemini results occurs. Classification still permits manual correction when AI is unavailable.
3. Credentials alone do not enable paid usage. A private, explicit manual-validation approval flag, provider allowlist, nonzero limits and the existing per-request confirmation are all needed. Default limits and allowlist are zero/empty. PredictLeads is not included in the staged configuration; later optional manual use needs separate approval.
4. The background worker explicitly receives blank paid-provider keys and disabled manual/AI flags. Its existing free-source worker remains unchanged. No paid-provider automation is added.
5. Logging redacts provider credentials from messages, headers, query parameters and exception/stack text. Provider failures remain sanitised; no raw response/request credential data is exposed.

See [non-secret staged settings](../../deploy/aws/phase2-integrations.env.example). This is a template, not a file containing copied keys, and it has not been installed on the server.

## Proposed live validations — NOT approved or executed

| Step | Exact bounded proposal | Estimated provider consumption | App reservation / prerequisites |
| --- | --- | --- | --- |
| Hunter discovery | One existing Meesho company-domain search, `limit=5`, current decision-maker filters | Expected 1 pooled credit for up to five returned emails; 0 if none under documented rules | Existing conservative reservation: 5 credits. Require explicit request approval; use cache first |
| Hunter verification | One selected professional email from the reviewed search results | Expected 0.5 pooled credit; actual response controls settlement | Existing reservation: 1 credit. **Separate approval after selecting the person**; reuse recent verification |
| TheirStack | One existing India technical-hiring request, `limit=5`, no pagination/enrichment/retry | At most 5 job credits | Reservation 5; source/HQ review required; no automatic approval of evidence |
| Gemini draft | One new draft for a qualified, verified Meesho/Razorpay recipient, using existing reviewed evidence | Paid-rate ceiling estimate **US$0.00305** at configured token caps | Propose authorising at most US$0.005 estimated cost; never regenerate Together AI |
| Gemini reply | One authorised, unanalysed existing real reply, if eligible | Same **US$0.00305** ceiling estimate | Separate confirmation; no fictional production reply, no automatic sending |
| PredictLeads | None | **0 credits** | Remains disabled for this phase |

Hunter [Domain Search / verification billing](https://hunter.io/api-documentation/v2) currently charges 1 credit per ten returned emails rounded up, and 0.5 credit for verification on this pooled plan. TheirStack [job billing](https://theirstack.com/en/docs/pricing/credits) is one credit per returned job, including its company profile.

Gemini's [official standard paid price](https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite) is US$0.30 per million input tokens and US$2.50 per million output tokens including thinking. `6,000 × 0.30 / 1,000,000 + 500 × 2.50 / 1,000,000 = $0.00305` per request. Two requests have a combined ceiling estimate of $0.00610; proposed approval ceiling $0.01. These are app estimates, not a provider invoice, tax estimate or a guaranteed provider-side cash cap. No grounding, browsing, tool call, token-count request or extra model request is proposed.

Any future trial limits must include usage already recorded this month; do not reset or discard ledgers to make a trial fit. Search/import success does not guarantee useful contacts or relevant companies. If no eligible verified recipient or unanalysed real reply exists, the corresponding Gemini validation waits rather than inserting fake data.

## Next approval: locked configuration deployment only

Request approval to transfer **only Hunter, TheirStack and Gemini** credentials from the existing private local `.env` to the existing root-owned production environment, and deploy the reviewed Phase 2 changes. PredictLeads credentials stay local. This approval does **not** include any billable validation request or nonzero spending envelope.

After approval:

1. Recheck the Phase 1 image/data baselines and take the existing encrypted Outreach backup. Preserve the old immutable image, Compose file and private environment on the server. No Recruitment resources are involved.
2. Build from the Phase 1 baseline plus the Phase 2 files only; no new framework, schema migration or infrastructure. Preserve all root-private Gmail/signing/database configuration.
3. Transfer only the three named credential fields over existing verified SSH stdin into root-owned mode-0600 configuration. No secrets in command arguments, shell tracing, logs, frontend/build context, images, Git, temporary shared files or API responses. Do not export server secrets back to the laptop. Keep the previous configuration checkpoint root-private on the same server.
4. Apply the example's empty allowlist, false manual-validation approval flag and zero provider/AI budgets. Gemini may be selected/configured but its status must remain **unavailable pending approval**. No schedules are enabled or transferred; global pause remains ON and both sending flags remain OFF.
5. Apply only the worker environment overrides that blank paid keys and disable its manual AI/provider gates. Restart the existing services and check credential **presence only** in web; absence in worker; unavailable AI; unchanged templates, Together AI and other records; unchanged credit/AI ledgers; normal authentication/HTTPS/readiness. No provider validation request during this deployment.
6. On failure, restore the previous image, Compose and private environment. No data rollback or migration reversal is needed because this release changes no business records or schema. Keep pause and sending restrictions intact.
7. Present each bounded live request for its own approval, with the costs above, only after locked configuration passes. Do not enable recurring paid usage or start Phase 3.

## Validation and preservation

- **97 targeted isolated tests passed**: production integration gating/redaction, production configuration/worker safeguards, Hunter/TheirStack improvements, Gemini drafting and reply intelligence, and Phase 1 reconciliation.
- Frontend TypeScript/Vite build passed. Compose validation passed; worker paid keys are blank and activation disabled.
- No schema changes detected. No local business-data migration or production deployment was performed. Git whitespace check passed.
- Production preservation checks cover 17 tables, including company/evidence/contact records, Together AI/all drafts and approvals, templates, Phase 1 audit history, provider/AI ledgers and delivery settings. Read-only hash manifests are retained in this directory; final equality result is recorded in the task report.
- Only Hunter and TheirStack's documented free account/balance lookups were made. No discovery, verification, Gemini or PredictLeads credit consumption occurred. Existing user data and local changes were preserved.
