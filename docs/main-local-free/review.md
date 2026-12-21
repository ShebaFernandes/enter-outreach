# Main local workspace — manual free discovery

Switched on 20 December 2026 (IST) at the user's request.

- Database: existing `enter_outreach`, `127.0.0.1:5434`; not production or the temporary Phase 3 review copy.
- Frontend: http://127.0.0.1:59738/ with `VITE_OUTREACH_DATA=real`.
- Backend: `scripts/local_free_workspace.py web` on 127.0.0.1:8001. Existing `.env` unchanged; provider/OAuth keys removed only from this process's settings.
- Free discovery is the existing Entrackr RSS and registered/reviewed Greenhouse and Lever jobs implementation; no mock function replacements.
- Only manual discovery: the old offline worker was stopped; no main-database scheduler started.
- Global pause verified ON. Real sending/Gmail access OFF. AI disabled. Every paid-provider request/spending limit zero, manual provider allowlist empty.
- Additional HTTP guard permits only the existing public free-source paths; other urllib destinations fail closed. No provider request or source check was made during the switch.
- Existing local manager account signed in normally using its existing private login. No password, account role or ownership changed. This is the historical local account, not production Sheba credentials.
- Existing business counts preserved: 52 companies, 16 drafts, 9 approvals, 6 templates. Historical provider/AI usage counts remain 9/3; no new usage.
- Real-record workspace visibly loads 19 currently matching India/HQ-review companies. Legacy local duplicate identities remain as they existed; no reconciliation, deletion or production data migration was performed.

Starting the web backend does not enable daily automation. Changing a display filter does not change discovery providers. The next user step is one manual Find companies click, then review the resulting status rather than repeatedly retrying.

## Update — daily automation approved, 20 December 2026

Daily free checks are now enabled for the sole active local manager at the existing **09:00 IST** time. Next run: **21 December 2026, 09:00 IST**. The existing worker is running under the same free-only launcher; no immediate source check was made while enabling it. Earlier manual-only notes above describe the initial setup.

Funding uses Entrackr; hiring currently monitors the reviewed Razorpay/Greenhouse and Meesho/Lever boards only. Genuine 30-day vacancy history and previous-client reactivation are supported when their evidence prerequisites exist. New CTO and US-to-India expansion discovery are not supplied automatically by these three free adapters; existing manually reviewed/news integration support does not mean they are enabled in this daily free-source run.

Global pause ON, real sending OFF, paid budgets zero. No email is generated, approved or sent simply because a company is discovered. Local automation requires the computer awake and the existing worker running. It is not an always-on production deployment or automatic launch after a machine restart.

## Update — expanded new-company discovery, 20 December 2026

The two-board-only limitation is superseded by the local expansion described in `../free-discovery-expansion/review.md`. The scheduled run now includes Jobicy's public India-eligible job feed/status monitoring and general GDELT company-news candidates. No paid provider was enabled. The first expanded run is queued after the existing cooldown, then daily 09:00 IST. Live expanded-source results have not yet been validated; check actual run history. Real client data and genuine continuous vacancy history remain prerequisites.
