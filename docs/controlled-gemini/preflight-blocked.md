# Controlled Gemini production validation — preflight blocked

19 December 2026. **No generation request executed. No new draft created. Zero tokens and zero additional cost.**

## Read-only checks

- Production Gemini credential is present; its value was not displayed or transferred.
- Configured model is `gemini-3.5-flash-lite`, listed in Google's current public model documentation. Project-specific access could not be verified.
- Production token limits are 6,000 input and 500 output. Published Standard rates match the configured estimates: $0.30/million input and $2.50/million output including thinking. The configured request ceiling is $0.00305000, below the user's $0.01 maximum; the existing app's per-request cap is stricter at $0.005. No grounding, tools, extra countTokens calls or retries were proposed.
- Google AI Studio's signed-in account is Sheba's ENTER account. Its `enter` project shows Tier 1 but **Action needed**. Projects also displays **Failed to list API keys: permission denied**. Billing displays **Another payment profile has an issue**; the payments pane also requests information/verification. These warnings do not establish which API operations would fail, but do prevent a clean verification of the production key's project and billing/access readiness. No billing, permissions, payment profile or key changes were made.
- Together AI approved draft `9e09df18-da6f-4113-911b-ba323d738f20`, revision 4, remains approved. Its existing hiring template and CTA are identified. Reviewed evidence describes Machine Learning Engineer – Inference in San Francisco; no original posting date or funding claim is available. A future test must not claim funding, a newly posted role, a mandate or unrelated business achievements.

## Outcome and next step

The user's required billing/access preflight is unresolved, so the authorised generation was not attempted. Public model documentation is not proof that the configured project/key can use that model. No fabricated or mock email is presented as a live result.

Account owner should review `enter` → Action needed in Google AI Studio and resolve/clarify the billing and API-key access warnings, using the account that owns the configured key. Do not purchase credits or change permissions automatically. Once project/key readiness is established, the single approved generation can be prepared without modifying the original draft, using a separate internal-review draft and the existing branding/template layout.

Standing provider/Gemini budgets remain zero, global pause ON, real sending OFF, and automatic paid usage disabled. No Hunter, TheirStack, PredictLeads or Gemini API requests, code changes, deployment, emails or Phase 3 work. AI usage ledger remains at three historical entries.

References: [Google model](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite), [Google Standard pricing](https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite). Production preflight: preflight.json.
