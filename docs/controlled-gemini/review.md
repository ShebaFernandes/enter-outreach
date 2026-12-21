# Controlled Gemini production validation — completed

19 December 2026. One live generation request; HTTP 200. **Not mock.**

| Item | Result |
|---|---|
| Configured / provider-returned model | `gemini-3.5-flash-lite` |
| Requests / retries | 1 / 0 |
| Input / output / thinking tokens | 601 / 169 / 0 |
| Estimated actual cost | **US$0.00060280** |
| Reserved ceiling | US$0.00305000 |
| User maximum | US$0.01 |
| Test draft | `9cc9c513-204f-44f2-bd30-cc9562093ca8` — draft, unapproved, unscheduled, not queued |
| Internal review campaign | `3d4e2523-5089-4f9d-b521-5920f25205e1` — draft, one-time, no next run or follow-ups |
| Original Together AI | Approved revision 4, unchanged |

## Billing and cost handling

The earlier preflight warning is preserved in preflight-blocked.md. The user explicitly deferred the billing warning and directed completion. No billing, payment, key or permission changes were made. Public model/pricing documentation matched production estimates; the request was prepared locally and bounded using the existing 6,000-input / 500-output token limits. Its conservative input-size check was 4,655 bytes plus the existing allowance, within the cap. Existing production max-request cost of $0.005 also remained stricter than the user's $0.01 approval.

Google accepted the one authenticated generation request and returned the configured model and token counts. This confirms live generation access at the time of the test; it does not resolve the console warning. No metadata, model-list, token-count, grounding, billing-account or other provider API request was made. Cost is calculated from provider-reported usage at published Standard rates ($0.30/million input, $2.50/million output), not an invoice: `601 × 0.30 / 1,000,000 + 169 × 2.50 / 1,000,000 = $0.00060280`.

## Content and template preservation

Only Together AI's saved reviewed evidence was supplied: Machine Learning Engineer – Inference in San Francisco, with original posting date unconfirmed. The output cites that exact reviewed evidence. No funding, 30-day vacancy duration, recruitment mandate, newly confirmed posting date, prior client relationship or unsupported recipient details were introduced.

Live Gemini generated the subject and personalised paragraphs. The existing hiring template supplied fixed heading, greeting, manager-approved figures, signature, branding and tagline. Those static claims were retained from the approved template; they were not generated or independently verified by Gemini. The original template, original approved draft and all existing approvals were unchanged. The existing CTA remains “Share Your Hiring Requirements ↗” at https://enter.careers/#what-building-section.

A separate internal-review campaign/recipient was created through existing models/enrolment; the existing generation service reserved and settled the single AI usage event. The existing edit service placed validated generated paragraphs into the approved template layout; the new draft remains unapproved. No production code was changed or deployed.

## Email

**Subject:** Machine Learning Engineer - Inference role at Together AI

BUILDING WHAT'S NEXT.

Here's to your next chapter.

Hey Vipul,

I saw your active listing for a Machine Learning Engineer - Inference in San Francisco.
Through ENTER Recruitment, we provide specialized engineering recruitment support tailored for technical teams building out their infrastructure.


55+ Startup partners · 125+ Successful hires · 100K+ Talent network


Would you be open to discussing how we can assist with your current hiring for this role?

Warmly,

Dikshita Verma
Founder, ENTER


Good people. Meaningful work.


[Share Your Hiring Requirements ↗](https://enter.careers/#what-building-section)

[Full branded internal preview](email-preview.html)

## Safety

All pre-existing protected records and existing draft/campaign/recipient/AI-usage rows matched their before-test fingerprints, including Together AI revision 4, templates, contacts, evidence, approvals, other-provider usage and delivery history. Only the authorised internal test campaign/recipient/draft, AI usage and audit entries were added. No approvals or outbound messages were created for the test draft.

The request allowance existed only in a disposable operator process. Standing web/worker provider and Gemini budgets stayed zero and were verified after the process exited. Global pause ON, real sending OFF; automatic paid-provider use disabled. No retries, Hunter/TheirStack/PredictLeads requests, emails, purchases, deployment, Recruitment changes or Phase 3 work.

Evidence: trial-preflight.json, result.json, safety.json. [Google model](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite), [Standard pricing](https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite).
