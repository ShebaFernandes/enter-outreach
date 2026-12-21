# Complete Inbox visual refinement

The Inbox is now a compact viewport-height email workspace. The redundant All row is removed. Conversation rows group contact and timestamp on one line, followed by company, subject, a short preview and status. The list and conversation panel scroll independently on desktop, avoiding an outer page scrollbar. Header controls, metadata, message spacing, reply status, contextual sections, rich reply editor and review action use consistent sizing.

Read/unread remains the only conversation menu action. Company details and BD notifications stay in collapsed sections. Reply status, eligible Analyse with AI and Change status remain; the manual selector opens as a compact popover and closes after the status is saved. The existing paid confirmation and provider rules are unchanged.

On mobile, the list and selected conversation each occupy the available content width. Conversations returns to the list with the existing unsaved-reply guard. Search remains available. The existing four sidebar items are unchanged. No removed filter, metrics card, outcome panel or new sending workflow was added.

Validation: frontend TypeScript/Vite build passed. Isolated mock browser checked conversation selection, read/unread, BD notification review, manual classification, search with and without a match, mobile back navigation and re-selection. A typed reply was saved into the existing Email Studio as an unapproved Draft with Submit for approval; no new delivery was attempted. The database-backed fixture passed, asserting persistent read/notification state, no extra sent messages, no real deliveries and global pause ON. Desktop viewport/page dimensions matched at 1512×805; mobile matched at 390×844 with no outer overflow. The temporary test database was removed and mock frontend stopped.

Real-workspace fingerprints of all drafts, approvals, templates, campaigns and outbound records matched before/after. Together AI remains approved at the user's current revision 4. Real sending OFF; global pause ON. Gmail sync and paid AI were not invoked. Near-instant Gmail updates remain pending for production.

Files changed: frontend/src/Inbox.tsx, frontend/src/MailWorkspace.css, frontend/src/main.tsx. No backend or data changes. Screenshots use disposable mock data: desktop.png, mobile-conversation.png, mobile-list.png.
