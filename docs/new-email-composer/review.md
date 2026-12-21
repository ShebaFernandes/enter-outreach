# New Email composer — validation

18 December 2026

New Email opens a centered composer with a contact selector, subject and rich-text body. Manual Save draft makes no AI request and leaves status Draft. Optional AI/template generation uses the existing service, paid confirmation and shared budgets. After selecting a prepared contact, the existing audience's follow-ups and schedule are editable in the same composer. These remain shared audience settings, explicitly saved; existing follow-up records are retained.

The new manual-save action uses existing recipient scope, eligibility, content sanitization, transaction locks and audit records. It preserves an existing initial email instead of replacing or approving it. The UI offers Open existing email for this contact. Existing draft edits still require reapproval. No models or migrations were added.

The normal contact picker now excludes fictional .example companies and addresses when data=real. Test records remain stored. Recipient search/pagination and refreshed audience enrollment are supported. New Email resets previous personalisation inputs to avoid carrying context between unrelated emails. Unsaved writing has a discard confirmation.

Validation:
- Complete backend regression: 251 tests passed, including manual creation, no AI calls, unapproved-send rejection, approved-content preservation, owner scope, invalid contact/content rejection and real/mock picker separation.
- Frontend TypeScript and Vite build passed; patch whitespace check passed.
- Isolated browser: manual writing → Draft → Submit → Approve → mock send → Inbox reply → reviewed reply → mock send. Two mock deliveries, two approvals, three follow-ups cancelled after reply. Separate mock AI generation created an unapproved draft; no real provider calls.
- Desktop and 390×844 mobile composer checked. Mobile page width 390px, dialog width 374px, no horizontal overflow. Screenshots contain only disposable fictional test data.
- All 16 original drafts and 8 approvals unchanged. Together AI remains approved at revision 2. Global pause ON; real sending OFF.

Temporary test database removed and mock frontend stopped. Normal local backend refreshed. Scheduler mode was not changed. No paid calls, real emails, DNS changes, deployment or push.

Live sending remains a separately approved test; it was not enabled or exercised here.
