# PredictLeads private setup — no live trial performed

18 December 2026. The adapter uses the official v3 schema linked by [PredictLeads Swagger](https://docs.predictleads.com/swagger): https://docs.predictleads.com/schemas/open_api_schema.json . No unofficial scraper or additional infrastructure is used.

1. Visit [PredictLeads pricing](https://predictleads.com/pricing), choose the introductory signup and verify your email. Do not purchase a credit pack or enable a paid refill.
2. Open **Your Subscription Plans**. Copy the **API key** and **API token** privately. Both are required. Confirm the account actually shows the introductory balance before requesting any trial.
3. Edit only the existing private `/Users/enter/Desktop/enter-outreach/.env` on your computer. Add the two values under these names (do not paste the values into chat):

   ```dotenv
   PREDICTLEADS_API_KEY=your_private_key
   PREDICTLEADS_API_TOKEN=your_private_token
   ```

4. Keep the existing credit safeguards. Locally these are `OPPORTUNITY_PROVIDER_DAILY_REQUESTS=5` and `OPPORTUNITY_PROVIDER_MONTHLY_CREDITS=20` **per provider**; adding credentials neither raises them nor authorizes spending. Keep `EMAIL_SEND_ENABLED=False`, `REAL_EMAIL_SENDING_APPROVED=False`, and global pause ON. Restart only the local backend to load privately configured credentials. No production deployment is needed.
5. In Workspace → **＋ Add companies → Find company signals**, select Funding, Engineering hiring, Technology leadership, or US → India expansion. Opening the menu/modal does not call PredictLeads. A request requires the explicit credit confirmation. Do not confirm a live request until its trial has been separately approved.

## Verified public pricing, not an account entitlement claim

The [current official pricing page](https://predictleads.com/pricing) advertises **$20 introductory credits**. It is not a recurring 100-request allowance. Discovery costs **one credit per returned record**, including multiple records referring to the same company. Small paid top-ups start at $10, at $0.04/credit in the entry tier; nothing has been purchased. The displayed account balance and applicable credit conversion must be checked before any trial. [Delivery/account guidance](https://predictleads.com/data_delivery).

A proposed first trial, **not executed or authorized by implementation approval**, is one India funding discovery request, at most five returned records / five credits. At the published entry-tier rate that is up to approximately $0.20 of credit value. No additional company enrichment, email lookup, verification or Gemini call is included. An empty result costs zero provider discovery records; our app retains its conservative reservation if actual consumption cannot be established. Errors/timeouts do not trigger retries.

## Adapter contract

- Base: `https://predictleads.com/api/v3/`.
- Credentials: `X-Api-Key` and `X-Api-Token` headers, never URL parameters.
- Funding: `GET discover/financing_events`, `company_location=India`, recent detection window; the actual effective date must independently be within 30 days. Loan/grant/debt-only and undated rounds are not passed off as recent startup equity funding.
- Hiring: `GET discover/job_openings`, `company_location=India`, `location=India`, `title=engineer`, `active_only=true`, recent discovery. Local filtering requires an actual technical role and a recent source observation. This bounded default is not exhaustive coverage of every data-science title.
- Leadership: `GET discover/news_events`, India company-location filter, `categories=hires,promotes`; require a CTO/technical/engineering-leader role and an actual dated announcement.
- Expansion: `GET discover/news_events`, `company_location=United States`, `categories=expands_offices_to,expands_offices_in`; require structured India event geography, source/date and no planned-only claim. US headquarters and actual expansion still need administrator confirmation before outreach eligibility.
- Every request has `limit=5`; no automatic pagination or extra credit-consuming enrichment. Repeated successful searches reuse the saved result for 24 hours; an uncertain claim is blocked pending review.
- Company name/domain is resolved from JSON:API relationships. **CompanyLite is not headquarters evidence.** If a response includes a specific non-fuzzy headquarters location it may inform the company record; otherwise the candidate stays HQ-unconfirmed. Review it with an original headquarters source, not a guessed domain/location. Source evidence is never auto-approved.

The public Swagger currently publishes v3; other documentation also describes v4. This adapter deliberately pins v3 and fails closed on malformed responses rather than mixing versions or substituting mock data in the real workspace. A separately approved live trial must confirm actual account access and data quality.
