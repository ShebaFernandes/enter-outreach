# Preview link fix: deployed 20 December 2026

Release enter-outreach-release:20261220-preview-links-polish-01. Frontend only; backend, worker, database and environment unchanged.

Preview-only DOM copy adds target=_blank and rel=noopener noreferrer to supported HTTP(S) links. Iframe permits popups to leave its sandbox, but retains script, same-origin and form restrictions. Invalid/credential-bearing link URLs are inactive in the preview. Saved HTML is never rewritten.

Fresh encrypted off-host backup and isolated restore: all 32 tables matched. Before/after 23 protected CRM tables and 393 backend files matched, preserving Prozo, templates, links, drafts, approvals and Together AI. 21 Workspace companies. HTTPS readiness and authentication checks passed. Pause ON, sending OFF, paid budgets zero. No emails or provider requests.

Production browser confirmed CTA attributes _blank / noopener noreferrer. Clicking opened a separate tab at https://enter.careers/#what-building-section and retained the original email preview; Review & send stayed disabled. The browser click observer timed out after opening the tab; tab inventory and intact preview subsequently confirmed successful navigation. Recruitment website only viewed, never changed or submitted.

Frontend build passed. Rollback: restore /etc/enter-outreach/preview-links-predeployment.compose.yaml to /opt/enter-outreach/current/deploy/aws/compose.yaml on the dedicated Outreach host and run docker compose --env-file .env.production up -d --no-deps --no-build web from that directory. Previous review-send image retained. No database restore/migration required; never remove volumes.
