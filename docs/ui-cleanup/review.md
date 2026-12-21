# Outreach and Inbox visual cleanup

The user identified alignment, clutter and clarity problems in all three areas: tables, composer and Inbox. This pass preserves the existing APIs and workflows.

- Removed the obsolete mail-layout override block and consolidated mail styling in MailWorkspace.css, scoped to Outreach and Inbox.
- Aligned tab bars, primary actions, table columns, search/filter controls and status labels. Removed repeated section titles and main-page AI usage clutter; usage remains in composer Options.
- Composer uses one column with aligned addresses, subject and preview, a compact formatting toolbar, collapsed Options and visible footer actions. Empty template preview panels are hidden.
- Inbox uses consistent pane widths, message spacing, restrained status indicators, a compact Reply Insight row, a proper action popover and expandable older messages.
- Display-only HTML-to-text extraction preserves paragraph and signature line breaks without modifying saved emails. Images, scripts and remote content are not executed by this extraction.
- At phone widths, tables become compact rows retaining identity, subject, status and the relevant action. Inbox panes stack, filters wrap, tabs remain on one line and dialogs fit the viewport.

Validation: TypeScript/Vite build passed; git diff whitespace check passed. A disposable PostgreSQL browser fixture completed the normal mock drafting, submission, approval, send and same-thread reply flow, asserting two mock sends, two approvals and three cancelled follow-ups. The fixture passed and its database was removed. Desktop, 700px, 390px and 360px layouts were inspected. Phone page width matched the viewport; a 360px viewport contained a 344px dialog.

No backend code, credentials, live records, approval snapshots, sending gates or scheduler settings were changed in this pass. Opportunities and Settings retain their existing styling. No paid calls or real emails were made.

Screenshots in this folder use isolated fictional data. They are not records added to the default workspace. The mock fixture unpauses only its disposable database to test sending; the normal workspace remains separate.
