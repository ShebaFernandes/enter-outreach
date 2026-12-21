# Reply status UI cleanup

Reply insight is now Reply status. The panel shows the actual classification, Analyse with AI when eligible under existing controls, and collapsed Change status. Expanding Change status reveals only the existing classification choices and Save action. Technical reasons, raw JSON, detailed history, summary and next-action text no longer render in this panel. All metadata remains stored; no backend data or logic was removed.

Existing AI eligibility, explicit paid-request confirmation, ceilings and no-retry behaviour remain unchanged. Manual changes use the existing correction API and preserve classification history, notification behaviour, suppression and follow-up cancellation. No automatic AI reply or sending behaviour was added.

Validation: frontend TypeScript/Vite build passed. Database-backed isolated browser check manually changed a reply to Information requested and confirmed the persistent manual source/history. The fixture asserted three follow-ups remain cancelled, no extra sent messages, zero real deliveries and global pause ON. AI/provider keys are disabled and external sockets blocked in the isolated environment; no AI request was attempted. Desktop and 390×844 mobile layout checked, page width 390px. Disposable test database removed and temporary mock frontend stopped.

Real-workspace fingerprints of all drafts, approvals, templates, campaigns and outbound records match before/after. Together AI remains approved at the user's current revision 4. Real sending OFF; global pause ON. No real replies, notifications or classifications were modified.

Screenshots: desktop.png and mobile.png use disposable fictional data. Analyse with AI is hidden in this mock environment under the unchanged provider eligibility conditions.
