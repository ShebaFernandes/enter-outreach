# Review & send: deployed 20 December 2026

Release enter-outreach-release:20261220-review-send-polish-01. Compiled frontend only, atop the existing template-logo release. Backend and worker unchanged; no migrations or environment changes.

One Review & send button replaces the separate unified-workspace approval actions. It uses the existing transactional workspace/send endpoint: explicit confirmation approves the current revision and queues delivery only after safety checks pass. No approval is recorded when paused or real sending is off. Rejected/cancelled/locked drafts cannot use this action. Existing non-unified approval screens unchanged.

Fresh encrypted off-host backup and isolated restore matched 32 tables. Before/after all 23 protected CRM tables and all 393 backend files matched. Prozo draft, contacts, template content, links, approvals and Together AI unchanged. Workspace count 21. HTTPS readiness, authenticated reads and anonymous access denial passed. Worker unchanged; provider budgets zero, global pause ON, real sending OFF. No provider request, approval, queue or email triggered.

Production browser opened Prozo's existing email and confirmed Review & send is visible and disabled. Screenshot live-prozo.png. Existing isolated workspace tests: 10 passed. Frontend build passed.

Rollback: restore /etc/enter-outreach/review-send-predeployment.compose.yaml to /opt/enter-outreach/current/deploy/aws/compose.yaml on the dedicated Outreach host, then run docker compose --env-file .env.production up -d --no-deps --no-build web from that directory. Prior template-logo image retained; no database restore/schema rollback required. Never remove volumes. Recruitment unchanged.
