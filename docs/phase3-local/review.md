# Phase 3 — intelligent automation, local implementation

19 December 2026. **Local only. No deployment, live source/provider requests, emails, purchases or Recruitment changes.** Existing local table counts and fingerprints are unchanged. Provider/Gemini budgets remain zero, global pause ON and real sending OFF.

| Area | Implemented / repaired |
|---|---|
| Account-specific free discovery | Enabled schedules use the authenticated active owner's scope. Disabled former accounts are skipped; ownership is never reassigned. |
| IST scheduling | Configurable HH:MM in Settings, explicit Asia/Kolkata display, persistent next run, last run, success and failure information. Defaults to 09:00 IST for a newly configured schedule. |
| Overlap and restart recovery | Atomic account claims, 15-minute leases, run IDs, durable cooldowns and stale-run recovery. Malformed schedules no longer stop other owners. Missed days do not cause catch-up loops. |
| Request reuse | Shared compact public Entrackr snapshot for one hour; separate account cooldowns, existing board/provider backoff and per-source limits. No paid fallback. |
| Discovery history | Counts, actual newly created opportunity IDs, ten recent run summaries and source/board failure reasons. Fixed missing previous-client reactivation counts/IDs in free-job reports. |
| Employer assessment | Advisory direct-employer priority; staffing/client-advertising flags, name ambiguity and conflicting role-heading warnings. Existing review panel and sort are reused. Ambiguous companies remain available; nothing is automatically qualified or deleted. |
| Role matching | Shared matching across free/legacy employer boards and paid-import validation: AI/ML/LLM, AI research, GenAI, backend/frontend/full-stack, MLOps/AI infrastructure and relevant leadership. Unrelated sales/recruitment/product roles are excluded. Python-engineer coverage is retained. |
| Headquarters | Headquarters stays separate from job location. Existing India-base and verified US→India exception rules remain. |
| Campaign worker | Existing recurring preparation is now called by the existing worker, bounded to five due campaigns per tick. No automatic paid drafting, approval, queueing or sending. |
| Campaign safeguards | Current reviewed evidence, manually confirmed contacts, fresh real verification and permitted headquarters required for real contacts. Existing cross-campaign recipient deduplication, atomic preparation and failure/restart handling remain. |
| Backlog safety | Queued/retry deliveries over one day overdue are held for manual review/requeue. An explicit human requeue refreshes a past due time; future schedules remain intact. No catch-up burst. |
| Follow-ups | Existing day 4/7/14 preparation and per-message approval retained. Replies, unsubscribes and permanent bounce events stop/cancel pending outreach through existing suppression rules. |

## What runs automatically — and what does not

Free discovery runs only when that account's daily schedule is explicitly enabled and the existing worker is running. It is independent of the delivery pause; it cannot call paid providers or email services. No existing real schedule was enabled during this work.

Recurring campaign preparation requires an active due campaign **and global pause OFF**. It prepares only eligible recipients and unapproved template drafts. With the required global pause ON, this preparation remains blocked. The worker's mailbox/delivery branch still additionally requires both real-sending flags. No sending flag or global pause was changed outside isolated fixtures.

Humans still review source evidence and employer identity, qualify the lead, select/confirm a decision-maker, approve credit use, approve emails and decide whether to queue delivery. Hunter/TheirStack/Gemini request approvals and caches remain; PredictLeads automatic use remains disabled. A direct-employer recommendation is not verification or a mandate.

## Six business triggers

| Trigger | Current automation and evidence boundary |
|---|---|
| Recent funding | Entrackr reports recent dated announcements with an explicit India company-base statement. Source publication dates are preserved; actual round details require review. No hiring is inferred. |
| AI/engineering hiring | Reviewed employer Greenhouse/Lever boards are checked for relevant India roles. TheirStack remains explicitly approved/manual only; its local request now includes India HQ, India job location, open status, recent postings and targeted titles. |
| Vacancy open 30+ days | Requires genuinely continuous observation. Monitoring gaps over two days, disappearance/reappearance or a changed role at the same URL reset the observation period. No age is inferred from first discovery or an unknown posting date. |
| New CTO appointment | Existing evidence-based ingestion remains. A CTO vacancy is only a hiring signal, not an appointment. No new automatic news provider was enabled. |
| US expansion into India | Existing explicit US-base confirmation and reviewed, current expansion evidence are required. An India job location alone never establishes expansion or India headquarters. |
| Previous-client hiring | Existing client CSV/company relationship flag plus current hiring signals drive reactivation. Unknown prior relationships are not invented. |

## Validation

- **371 backend tests passed** using a separate PostgreSQL test database and mock providers; external sockets are blocked by the isolated runner.
- Frontend TypeScript/Vite build passed; no new dependencies.
- Concurrent workers, IST schedules, account isolation, malformed-state repair, source backoff/cache, changed-role/gap age reset, previous-client history, recurring preparation, month-end scheduling, approval/suppression/follow-ups and backlog review were covered.
- Existing positive provider tests now declare fictional budgets explicitly rather than relying on the workstation's former nonzero defaults. Assertions and zero-budget rejection tests remain intact; real budgets were not raised.
- No new models or Phase 3 migrations. Main local database remains unchanged, including templates, drafts, approvals and Together AI.

## Remaining limitations / local prerequisite

The ordinary workstation database has the **pre-existing unapplied `crm.0014_company_canonical_company` Phase 1 migration**. It was not applied or reconciled during this task, preserving all rows exactly. Apply that existing migration before manual local UI checks. Tests used the current schema in their isolated database. Production already had that migration in the previously validated Phase 1 deployment; verify it again before release.

Free discovery is bounded: Entrackr plus registered/reviewed employer boards, up to five boards/run and fifteen relevant vacancies/board. This is not comprehensive India coverage. Boards not observed regularly cannot acquire a genuine continuous 30-day history. Leadership and expansion automation remain limited by existing reviewed sources; no provider was added. Employer/agency detection is advisory, based on saved text/profile evidence; direct-employer identity and mandate acceptance still need human review. Previous-client reactivation requires the real client list/relationship flag.

## Proposed production deployment — approval required

1. Verify the current Hunter-improvement production image, schema, zero budgets, pause/sending controls and data baseline. Take a fresh encrypted backup and validate an isolated restore; retain the current image/configuration for rollback.
2. Build a minimal release from that existing image using only the reviewed Phase 3 backend files and compiled frontend assets. No infrastructure, credentials, packages, migrations or business-data reconciliation are required for production.
3. Deploy and verify health, authentication/account isolation, preservation of existing company/contact/template/approval/Together AI records, source schedule ownership, zero provider budgets and worker gates. Use mocks or read-only checks; no live paid calls or emails.
4. Preserve existing enabled flags. Configure/enable Sheba's free daily time only when explicitly approved. Keep global pause ON, real sending OFF and automatic paid usage disabled. Roll back the application image if validation fails; do not overwrite business data or remove volumes.

Evidence: `validation.json`, `preservation-before.json` (counts/fingerprints only), `files.json`; final test log is `/tmp/enter-phase3-final-regression.log`.
