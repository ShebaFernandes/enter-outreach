# Phase 4 — compact Settings (local only)

Review: http://127.0.0.1:59738/ → Settings. The isolated review Chrome tab is signed in and left on Discovery.

| Tab | Existing functionality retained |
| --- | --- |
| Discovery | Daily free discovery, IST time, enable/pause, manual check, last/next run, ten-run history, source details, adding reviewed India employer boards and coverage notes. |
| Integrations | Hunter, TheirStack, Gemini and PredictLeads; saved-configuration flags, manual availability, recorded success, read-only budgets and ledger usage. |
| Email | Gmail OAuth, real-sending status, global pause, global/per-account limits, cross-campaign cooldown, existing account sync/disconnect, per-audience Day 4/7/14 follow-up configuration. |
| Advanced | Offline SPF/DKIM/DMARC format checks, suppression list, administrator guidance and audit activity, local-only simulated mailbox tool. |

No framework, module, model, migration or production configuration added. Existing backend handlers remain responsible for authorisation and all mutations. The existing delivery-settings response now includes a credential-free read-only integration summary; this does not call providers or reserve usage. The unused legacy discovery-scheduler UI is no longer duplicated alongside the active daily free scheduler; its existing backend remains unchanged.

## Honest status and limits

- **Configured · locked:** credentials exist, but manual usage is not currently allowed, has no recorded successful validation, or a budget/cooldown gate blocks it.
- **Operational:** an enabled manual request path and a recorded successful validation exist. This is historical evidence, not a fresh authentication probe; last-success time is displayed.
- **Disabled:** credentials are absent. Manual request availability is shown separately for all providers.
- **Simulated:** permitted local AI simulation or the explicitly offline discovery review runtime. Production disables this mode.
- Available app allowance is calculated from existing shared limits and ledger reservations. **Provider account balances remain unavailable**, because they are not stored and no balance request was authorised. App allowance is not presented as the provider's balance.
- Paid automation remains disabled. Budget controls are displayed read-only; deployment environment configuration is the existing authority.
- Developer tools require both DEBUG/local mode and allowed simulation. Production has DEBUG false and simulation disallowed. Simulated sender accounts are omitted from the normal production Settings list; local tools and records remain intact.
- Follow-up changes use the existing campaign update endpoint and affect future initial deliveries; existing jobs are retained. No campaign settings were changed during review.

## Validation

- **33 targeted backend tests passed:** 19 Settings/integration tests and 14 existing free-scheduler/admin-pause regressions. New tests cover no requests/reservations, secret redaction, zero-budget status, historical success versus enabled availability, production tool hiding, explicit simulation, authentication and account-specific validation history.
- TypeScript/Vite build passed.
- Actual browser checks: all four tabs, ArrowRight keyboard navigation, budget disclosures, existing schedule/history, Gmail/sending status, follow-up audience selection (unchanged Save disabled), collapsed Advanced rows, administrator logs, local mock modal open/close without submission.
- Desktop and 390px mobile screenshots inspected. All four tabs fit, controls wrap, and no horizontal page overflow occurs. Temporary mobile viewport reset.
- Original ordinary local database still matches all 32 table fingerprints. Together AI, templates and approvals unchanged. Review runtime AIUsage/ProviderUsage remain at their pre-existing 3/9 rows: no new usage.
- Global pause ON; real sending OFF; budgets zero; external sockets blocked by the isolated review runner. No live source checks, OAuth, sync, credits, emails, DNS changes or deployment performed.

The currently running review copy deliberately removes provider credentials, so it displays Disabled/Simulated rather than production's historical configuration. Production is untouched. Technical logs display only event time/action; no raw metadata or provider payloads are rendered. DNS checks remain supplied-record format checks, not live DNS validation.

Screenshots: discovery.png, integrations.png, email.png, advanced.png; mobile-discovery.png, mobile-integrations.png, mobile-email.png.
