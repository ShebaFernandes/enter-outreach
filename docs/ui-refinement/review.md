# Outreach and Inbox UI refinement review

> Historical UI-only review. The functional gaps below are superseded by [the completed functional validation](../functional-validation/review.md).

18 December 2026

## Changes

- Outreach now uses Emails (default), Campaigns and Templates tabs.
- Emails retains the existing draft APIs with search, campaign filter, ordering, pagination, lifecycle labels and centered preview/edit dialogs.
- Real-workspace draft listing excludes fictional `.example` records. Existing data is retained.
- Composer shows the authorised ENTER sender and recipient, subject, preview/edit, rich formatting and supporting research. Real Send remains disabled.
- Approved-content edits still use the original revision API, which invalidates approval. No draft content was rewritten.
- Campaign table reuses existing campaign APIs; details expose frequency, eligible audience enrollment, pause/resume and follow-up offsets. Existing templates remain editable with previews and mail merge; new template content is blank.
- Inbox retains real conversation data and chronological messages, adds manual Gmail sync, classification filters and short previews, and keeps paid classification confirmation and manual correction.
- Dialog keyboard handling supports Escape, focus return and focus containment.

## Verification

- TypeScript/Vite production build passed.
- Isolated PostgreSQL suite ran with mock AI/discovery/reply defaults and live integration gates disabled: 233 tests, 230 passed, 3 failed. All failures are in test_live_discovery and expect 2 provider calls while existing discovery makes 3. Discovery implementation was not changed for this task.
- Existing milestone 3 and 4 tests in that suite passed, including mock approval/delivery/conversation, stale approval, suppression, duplicate and follow-up cancellation checks.
- Browser inspected Emails, the unchanged Together AI approved email, Preview/Edit and rich formatting, keyboard dismissal, Campaigns and days 4/7/14 controls, Templates and blank new-template form, Inbox with the existing real self-test conversation.
- Browser did not submit paid classification, Gmail sync, campaign modifications, approvals, or sends.
- Database read confirmed global pause True, EMAIL_SEND_ENABLED False, REAL_EMAIL_SENDING_APPROVED False. Together AI remains approved revision 2. No live database writes were performed by this work.
- Screenshots: emails.jpg, composer.jpg, campaigns.jpg, templates.jpg, inbox.jpg.

## Remaining functional gaps — not a completed production workflow

- Existing draft model generates pending-approval emails directly; it has no separate editable draft/submission lifecycle. The Drafts filter currently covers rejected drafts requiring revision, not a new submit workflow.
- Existing conversation API has no read/unread state. Unread filters, unread conversation counts, and mark-read/unread are not implemented; the sidebar badge remains the existing unread BD notification count.
- Existing API has no reply-send endpoint. The reply box is local unsaved text with Send reply disabled; no false send action is offered.
- Campaign frequency exists, but campaign execution next-run values and recurring campaign automation are not exposed by existing campaign APIs. Table explicitly shows Unavailable. No new recurring scheduler was introduced.
- Campaign details link to reusable templates; no campaign-template binding exists in the current model.
- Template kinds currently support outreach/newsletter only, with no separate follow-up kind or template approval status. Existing content was not relabelled as manager approved.
- Options are still split between research (preview) and template/personalisation controls (edit), rather than one unified menu.
- Older sent messages are not automatically collapsed. Conversation read/unread, full classification history/usage display and the complete requested More menu remain unfinished.
- Not every mutation or responsive breakpoint has been browser-tested. A full browser-driven mock Approve → Send → Inbox run was not performed; backend mock regression coverage passed.
- Existing deliverability, public unsubscribe URL, restricted test script retirement and production pilot work remain outside this UI task and unchanged.

No paid API calls, real email sends, DNS/Workspace changes, deployment, push, or recruiter-project changes were performed. Existing integrations, records and safety controls were retained.
