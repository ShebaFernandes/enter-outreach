# Controlled TheirStack production validation

19 December 2026. Exactly one POST to `/v1/jobs/search`; HTTP 200. No retries, pagination, enrichment or other provider API calls.

| Metric | Result |
|---|---|
| Returned jobs | 5 |
| Accepted / rejected | 5 / 0 |
| New companies / hiring signals | 5 / 5 |
| Duplicate jobs created | 0 |
| Actual credits | **5**, confirmed by `X-Credits-Charged` and the usage ledger |
| Remaining credits | **335**, confirmed by `X-Credits-Remaining` |

Five accepted means five passed the existing import checks, not five qualified sales leads. No rejection reasons were produced. All evidence remains unverified.

## Request and safeguards

The authorised one-off request used supported company-HQ country IN and job country IN filters, `is_closed=false`, a 30-day posting window, page 0 and limit 5. It focused title patterns on AI/ML, LLM/GenAI, backend, frontend and full-stack engineers. Existing imported job IDs were excluded. The default provider ordering prioritises newer postings. This was request data in the disposable operator process; no integration code was changed or deployed. Existing headquarters validation, technical-role checks, ownership checks and company/source deduplication processed the response.

[Official job search filters](https://theirstack.com/en/docs/api-reference/jobs/search_jobs_v1) and [per-job API credit rules](https://theirstack.com/en/docs/pricing/credits).

## Saved opportunities

### SYMPHONI HR

- Vacancy: **AI Engineer**.
- Domain: `symphonihr.com`. Provider headquarters: India (IN).
- Provider posting date: **2026-12-19**; provider reports no closure. Job location: Bengaluru, Gurugram.
- [Preserved original listing](https://www.naukri.com/job-listings-191226011180).
- Signal: `4d3d4673-1694-40a6-ae55-edeecdbc20f3`. Source links, posting date, role requirements and company identity are saved in the existing Opportunities workflow.
- Business assessment: AI/LLM, RAG, embeddings and MLOps requirements are relevant. Provider industry is Human Resources Services; likely intermediary. End employer / mandate not established.

### CHC

- Vacancy: **Full Stack AI Engineer (.NET + Python)**.
- Domain: `chcinfotech.com`. Provider headquarters: India (IN).
- Provider posting date: **2026-12-19**; provider reports no closure. Job location: Greater Kolkata Area.
- [Preserved original listing](https://www.linkedin.com/jobs/view/4504321199/).
- Signal: `fbb97bd8-f132-4623-84aa-7039ab16c9ba`. Source links, posting date, role requirements and company identity are saved in the existing Opportunities workflow.
- Business assessment: Strong .NET/Python full-stack and GenAI/RAG requirement. Description explicitly says “Our client”; the recruiting company is not necessarily the end employer.

### ZettaMine Labs Pvt. Ltd.

- Vacancy: **[W452WLCM] Senior AI Security Engineer**.
- Domain: `zettamine.com`. Provider headquarters: India (IN).
- Provider posting date: **2026-12-19**; provider reports no closure. Job location: Bengaluru, Karnataka.
- [Preserved original listing](https://www.linkedin.com/jobs/view/4503342416/).
- Signal: `4e795b9e-df84-41cc-aa49-cba37eb814ce`. Source links, posting date, role requirements and company identity are saved in the existing Opportunities workflow.
- Business assessment: AI security requirement is relevant, but description opens with a conflicting “SAP Basis Consultant” headline and references another organisation. Role / end employer must be clarified.

### AKS ProTalent

- Vacancy: **Machine Learning Engineer**.
- Domain: `hrprofessionalservice.com`. Provider headquarters: India (IN).
- Provider posting date: **2026-12-19**; provider reports no closure. Job location: India.
- [Preserved original listing](https://www.linkedin.com/jobs/view/4504135007/).
- Signal: `2b59f620-7540-4b39-9866-8f7f831611fa`. Source links, posting date, role requirements and company identity are saved in the existing Opportunities workflow.
- Business assessment: ML engineering skills match ENTER, but provider industry is Human Resources Services and the description is generic; likely intermediary / uncertain client.

### Bayard Vacations

- Vacancy: **Senior AI/ML Engineer**.
- Domain: `bayardvacations.com`. Provider headquarters: India (IN).
- Provider posting date: **2026-12-19**; provider reports no closure. Job location: Bengaluru, Karnataka.
- [Preserved original listing](https://www.linkedin.com/jobs/view/4503934403/).
- Signal: `7c0cbd3b-7830-446f-878b-15766c38c3ff`. Source links, posting date, role requirements and company identity are saved in the existing Opportunities workflow.
- Business assessment: Strongest apparent direct employer: describes its own AI travel products, LLM/RAG agents, Python/FastAPI and leadership collaboration. Bengaluru on-site. Independent source review still required.

## Limits and preserved state

Job titles, dates, India headquarters and open status come from TheirStack. Original job pages were not fetched in this controlled test, so current vacancy availability and end-employer identity still need manual review. A posting is not evidence of funding, agency acceptance or a recruitment mandate. Funding signals and all protected contact/email/template/approval/history records remained unchanged; Together AI was preserved. No contacts were created or selected by this discovery run.

Razorpay contacts remain unverified and unselected. The apparent programme/shared contact has a durable `contact_manual_review` flag in the existing audit history; no new UI flag feature or code was introduced.

All standing provider/Gemini budgets are zero. Global pause ON, real sending OFF, manual provider allowlist empty; worker has no paid-provider keys. The one-off process exited and its temporary authority ended. No Hunter/Gemini/PredictLeads requests, emails, purchases, Recruitment changes, deployment or Phase 3 work.

Evidence: request.json, preflight.json, result.json (including returned job-description excerpts and exact response credit headers) and safety.json.
