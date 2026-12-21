# Discovery and contact improvements — validation review

18 December 2026. Scope: the three approved improvements only, using the existing workspace and database models. No UI redesign, migration, paid request, Together AI pilot, deployment or real sending.

## Completed

1. **Hunter:** decision-maker ranking uses verified business triggers and known company size. Founders/CTOs, engineering leaders and Talent Acquisition leaders receive context-dependent priority; recommendations never automatically select or approve a recipient. Saved Hunter search results are reused for seven days (empty results for 24 hours). Valid verification is reused for 30 days; temporary/unknown results for 24 hours. Changing an email address invalidates its verification. Durable request claims prevent concurrent duplicate spending. Uncertain requests stop pending reconciliation rather than retrying. Explicit credit confirmation and existing provider budgets remain enforced.
2. **TheirStack:** existing discovery is accessible from Add companies. Searches cover technical hiring in India and exclude already imported job IDs. Company headquarters comes from the company profile, separately from job location. Unknown/conflicting headquarters fails closed. US companies qualify only with separately reviewed US headquarters and current, verified India expansion evidence. An India job alone cannot qualify a US company. New evidence still requires review.
3. **PredictLeads:** official v3 discovery adapter supports funding, engineering hiring, technology leadership and actual India expansion signals. JSON:API relationships supply company identity; dates, geography and source evidence are checked independently. CompanyLite is never treated as headquarters proof. Unknown-HQ candidates require administrator source confirmation before eligibility. Requests are bounded to five results, with no automatic pagination, enrichment or retry. Successful identical searches reuse results for 24 hours.

## Validation

- Complete isolated backend regression suite: **307 tests passed**, including concurrent credit claims, lookup/verification reuse, explicit approval, headquarters/location distinction, US exception review, malformed/unsupported provider records and invalid headquarters URLs. External Python network access was blocked and provider responses mocked.
- Frontend production build passed.
- Schema check: no database migrations required. Git whitespace check passed.
- Chrome: both discovery actions present; confirmation is disabled until explicitly checked; PredictLeads offers all four signal types. Dialogs were cancelled without provider requests.
- Mobile: 390 × 844 viewport; credit dialog has no horizontal overflow.
- Read-only preservation check: contacts, drafts, approvals, templates, campaigns, recipients, outbound messages, provider usage, AI usage and Inbox replies unchanged against the start-of-task hashes. Together AI remains approved at its existing revision 4; no revision or content was rewritten.
- Global pause remains ON. Both real-sending flags remain OFF.

Existing free-source activity added eight owner-separated funding records during the session; audit actions were free_discovery_run/free_discovery_company/confirm_india_base. Those records and all prior records were preserved. No merge or deletion was performed.

## Genuine remaining gaps

- PredictLeads credentials/account entitlement and real response quality require a separately approved, bounded live trial. Implementation approval did not authorize spending introductory credits. Private account and credential instructions: [PredictLeads setup](predictleads-setup.md).
- Public pricing advertises $20 introductory credit value and one discovery credit per returned result. Check the actual account balance before any approved trial. No credits were bought or consumed.
- Hunter and TheirStack live data quality/coverage under these refinements has not been tested with credit-consuming calls. Ranking depends on available titles and company-size evidence; missing information is not guessed.
- Discovery is intentionally bounded and is not exhaustive coverage of every company or role. Headquarters confirmation is required where provider discovery responses lack headquarters evidence. Funding alone does not establish hiring; a posting or detection date alone does not prove continuous 30-day vacancy history.
- Uncertain provider requests require manual reconciliation before another attempt. This prevents duplicate charges after ambiguous failures.
- Previous-client data, genuine vacancy observation history, DNS authentication, public HTTPS unsubscribe, live Gmail validation and production hosting remain separate operational dependencies; none was changed or re-tested here.

## Browser evidence

![TheirStack credit confirmation](theirstack-confirmation.png)

![PredictLeads credit confirmation](predictleads-confirmation.png)

![Mobile confirmation](mobile-confirmation.png)
