# Phase 3 local integration and UI validation — 19 December 2026

Local review URL: http://127.0.0.1:59738/ (backend http://127.0.0.1:8001/).

## Environment and preservation

- Verified the ordinary database is `enter_outreach` at `127.0.0.1:5434`, inside existing local Docker container `enter-outreach-db`. No production connection or SSH was used.
- Took an encrypted custom PostgreSQL backup before migration, decrypted it privately and restored it into `enter_outreach_phase3_review_20261219`. All 32 table fingerprints matched.
- Reviewed and applied existing `crm.0014_company_canonical_company` to both local databases. It adds a nullable identity relationship and no-self-reference constraint; no identity reconciliation or ownership changes were performed.
- Final comparison of all 32 original tables' existing fields still matches the pre-migration backup. Existing users, companies, contacts, evidence, templates, drafts, approvals, audit history and Together AI remain unchanged. The migration record/new nullable column are the only intended differences.
- UI and scheduler run against the restored **review copy**, with a dedicated `phase3.review` account and explicitly fictional `.example` fixtures. Main local business records were not used for test mutations.
- `scripts/local_phase3_review.py` asserts a local database, removes provider/OAuth credentials from its runtime, sets budgets to zero and blocks external sockets. Entrackr/employer-source functions are replaced with offline fixtures. Simulated delivery history was inserted as fixture data; no send provider was called.
- Global pause remains ON, real sending OFF, paid-provider automation disabled. PredictLeads remains disabled. Original encrypted backup and private review login are in git-ignored `.local-backups/`, with private file permissions; passwords and keys are not in this report.

## Validation results

| Requirement | Result and evidence |
|---|---|
| Daily schedule in IST | Saved **17:45 IST** through actual Settings controls; reloaded page retained it. Loading controls are now disabled until saved settings arrive. |
| Last/next run | Running worker processed one deliberately due fixture schedule. Durable last-run timestamp and next 17:45 IST timestamp verified in DB and UI. |
| Run history / duplicates | Actual run recorded 2 mock companies and 2 mock opportunities, source outcomes and opportunity IDs. UI shows collapsed history. Repeated Find companies displayed “Already checked recently”; no source call, duplicate or usage row was created. |
| Employer qualification | Direct employer sorted above ambiguous/agency fixtures. Actual company panel displays intermediary/manual-review warning and source evidence. Ambiguous records remain available. No automatic qualification or deletion. |
| Role matching | Existing fixtures exercise AI/ML/LLM, generative AI, engineering and unrelated-role exclusions; targeted tests passed. UI shows the simulated LLM hiring opportunity. No real vacancy was fetched. |
| Recurring preparation | Existing worker tests verify one unapproved template draft, only new eligible recipients, future next-run calculation, skipped missed intervals, no paid AI/contact call or delivery, pause and restart recovery. Monthly schedule/template/audience/next-run controls inspected in UI. Running review instance correctly performs no preparation while globally paused. Positive preparation uses isolated test-database configuration only. |
| Follow-ups / backlog | Actual conversation displays all three Day 4/7/14 fixture follow-ups cancelled after reply. Existing mock regression tests verify unsubscribe/permanent-bounce suppression, approval requirements and overdue backlog held for fresh manual review. No sending gate was relaxed in the running review app. |
| Paid/send blocking | Runtime credentials absent, budgets zero, external sockets blocked; provider/AI usage row counts unchanged. Global pause blocks campaign/delivery ticks; Send email disabled in actual UI. No live requests or real emails. |

**102 targeted backend tests passed:** Phase 3 automation 25, existing functional gaps 21, existing delivery safeguards 56. TypeScript/Vite build passed. No full regression suite repeated unnecessarily; the preceding Phase 3 implementation had already passed 371 tests. `git diff --check` passed.

Logs: `/tmp/enter-phase3-ui-targeted.log`, `/tmp/enter-phase3-ui-functional.log`, `/tmp/enter-phase3-ui-delivery.log`.

## Local fixes from actual UI validation

1. Daily schedule controls could be edited before initial saved settings loaded, allowing a fast edit to be overwritten. Controls now wait for initial loading. Input events and Save time confirmation are explicit.
2. SQL business ordering could rank a vacancy with conflicting title headings as a priority direct employer. It now conservatively sorts multiple-heading vacancies for review; separate legitimate vacancy records do not create a false conflict. Two focused regressions added.
3. Backend run history previously had no corresponding UI view. Added a collapsed list within the existing source settings, showing timestamps, outcomes and failure reasons. No module or redesign.

## Genuine limitations / review points

- **Combined workspace approval UX:** the current unified composer intentionally uses an explicit Send confirmation that submits/approves/queues in one existing backend operation. It does not expose separate Submit/Approve buttons. With global pause ON, Send is disabled even for a draft. Therefore a separate manual approval-only transition cannot be exercised from this combined composer. This existing design is reported for your decision; it was not redesigned or silently changed during validation.
- Free-source and Gmail “Connected” labels describe saved configuration, not a live successful request. This review is offline, and must not be treated as fresh live-source/Gmail validation. Source run history explicitly identifies offline fixtures; reply insight says Simulated AI.
- Source coverage remains bounded to Entrackr and registered/reviewed employer boards. Advisory employer detection still requires manual judgement. Real continuous 30-day history and previous-client evidence cannot be fabricated.
- History displays the most recent ten runs, matching existing backend retention. This is not an unlimited execution archive.
- Production deployment, fresh live-provider coverage, real Gmail sending and Phase 4 were not attempted.

## Your review

The Chrome local review tab is already signed in. Start with Settings → Sources & daily checks: confirm 17:45 IST, last check, next check and Run history. Then return to Workspace and inspect the clearly labelled fictional direct employer, staffing intermediary and ambiguous company. The direct employer's View conversation shows cancelled follow-ups.

Private login for a fresh browser session: `.local-backups/phase3-review-login.json` (do not share). These are review-copy credentials, not your production password.

Local processes were left running: Vite frontend, offline Django backend and offline scheduler. Restart only these review services with `scripts/local_phase3_review.py web`, `scripts/local_phase3_review.py worker`, and frontend `VITE_OUTREACH_DATA=mock npm run dev -- --host 127.0.0.1 --port 59738 --strictPort` using the existing virtual environment. Never run `seed` again on this already seeded copy.

Evidence: `database-validation.json`, `final-preservation.json`, `runtime-validation.json`, `preservation-baseline.json`, `schedule.png`, `intermediary.png`, `followups.png`, `workspace.png`.
