# Hunter contact discovery — local improvement

19 December 2026. Local implementation only; no deployment or live requests.

## Changes

- Single domain-search request still capped at five results, personal addresses and public-found provenance. Removed mandatory decision-maker and seniority classification. Departments: executive, IT, HR, management, product and research. No fallback searches, pagination or paid retries.
- Reviewed technical hiring prioritises engineering leadership and CTOs; general/previous-client hiring prioritises TA and recruitment leadership. Funding and known early-stage company context prioritise founders/executives. HR leadership provides alternatives. Managers, heads, directors and lead title variants are recognised. Hunter decision-maker=true adds three points; it never confirms a recipient.
- Existing audit records store the authority hint. No new models or migrations. Historic contact records are not rewritten.
- Aggregate search diagnostics retain provider-returned row count, accepted row count, rejected row count, fixed rejection categories and actual credits (unknown stays unknown). Accepted rows may refer to the same existing contact; created count remains separate and contact records are deduplicated.
- UI distinguishes no provider results, application-filtered results, successful contacts and provider errors. Counts and reasons appear in collapsed Search details. Historical searches without diagnostics are not retroactively labelled.
- Preserved credit confirmation, fixed five-credit reservation, ownership checks, fresh lookup/verification reuse, uncertain-request blocking, professional/domain checks, suppression and manual selection. Numeric monthly budget comparison accepts string configuration safely.

## Validation

64 targeted isolated PostgreSQL tests passed: new Hunter tests, existing Hunter reuse, Opportunities and production integration controls. All external provider sockets blocked by the isolated runner. Frontend TypeScript/Vite build passed.

One initial new test fixture omitted required evidence-review attribution; corrected the fixture without changing the database constraint. Final suite passed.

Local safety check found pre-existing contact limits of 5/day and 20/month. Local private environment now sets provider and Gemini request/credit budgets to zero. Global pause remains ON; real sending remains OFF. Credentials not changed or exposed. Production settings and business data were not modified.

## Limits and next approval

These changes cannot establish why the historical Meesho search was empty: its original response counts were not retained. No real contacts were discovered during this work. Cache keys include request parameters, so an old negative result does not represent the new search; a new request still requires explicit approval and a nonzero authorised budget.

Approve deployment separately. A live Meesho lookup is a separate subsequent approval, not included in deployment.
