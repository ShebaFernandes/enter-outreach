# Email composer template selection

The email Edit view now places Choose template and Apply template above the subject. Applying a template opens a replacement confirmation; the subject, body and CTA are replaced only after explicit confirmation. Cancel and Escape do not apply anything. Funding templates show a context reminder if the email's supporting evidence does not establish funding.

Paid AI generation is a separate collapsed Generate with AI section, with the existing explicit paid-request confirmation and budgets preserved. Optional context remains collapsed. Template application calls the existing revision-aware regenerate API with a selected template ID; AI generation explicitly sends template_id=null. No parallel backend workflow, models or migrations were introduced. Existing rich editing, evidence, mail merge, follow-ups, scheduling and approval actions remain available.

Validation: frontend TypeScript/Vite build passed. Full isolated backend regression: 254 tests passed. Added regression checks that applying a template creates Draft revision 2, preserves the old approval snapshot, rejects stale revisions and direct approval without submission, makes no paid AI request even when Gemini approval is disabled, and respects global pause with zero outbound messages.

Browser checks: the real Together AI email was opened in Edit, a template selected and the confirmation cancelled; no content was saved or applied. An isolated database-backed mock browser test actually applied a manager template and asserted merged recipient content, new unapproved revision, one retained historical approval, zero outbound records and global pause ON. Desktop and 390×844 mobile picker/confirmation layouts checked; mobile page 390px and modal 374px. Escape cancellation verified. Temporary mock servers stopped and test database removed.

Final preservation check: all 16 original drafts and 8 approvals unchanged. Together AI approved at revision 2. Real sending OFF; global pause ON. No paid API calls, real email, DNS changes, deployment or push. Existing manager templates were not edited.
