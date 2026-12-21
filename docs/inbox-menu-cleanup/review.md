# Inbox conversation menu cleanup

The conversation ••• menu now contains only Mark as read/unread. Company details and BD notifications moved to separate compact, initially collapsed sections directly beneath the conversation header. The company/contact/verification/suppression information and Mark reviewed action use the same data and APIs. Notifications display their real unread count when present and an empty-state message when none remain. Context sections reset closed when switching conversations.

Validation: frontend TypeScript/Vite build passed. Isolated mock browser check selected a conversation, marked it unread then read, opened company details and BD notifications, marked an alert reviewed and verified the empty state, and inspected the minimal menu on desktop/mobile. At 390px the page width remains 390px. The fixture asserts the persistent read state and reviewed notification, unchanged number of mock sent messages, no real deliveries and global pause ON. Test passed and disposable database removed; temporary mock frontend stopped.

Real-workspace fingerprints of drafts, approvals, templates, campaigns and outbound messages matched before/after. Together AI remains approved at the user's current revision 4. No real Inbox actions were performed. Real sending OFF; global pause ON. No paid calls, real emails, deployment or DNS changes. No backend behavior changed.

Screenshots use disposable fictional data: menu-desktop.png, details-desktop.png, menu-mobile.png.
