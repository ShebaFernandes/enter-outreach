# Manager templates — completed

Two manager-supplied funding templates were added to the existing demo.bd workspace with the user's explicit approval of the subjects, buttons and links. Both use the existing ENTER HTML renderer, branding, template editor and mail merge; no renderer or delivery code was changed. Statistics are presented in a compact text row using the existing HTML format.

1. ENTER · Funding — Founder introduction (email template)
   - Subject: Congratulations on your fundraise — a quick introduction
   - Button: Explore ENTER → https://enter.careers/
2. ENTER · Funding — Hiring support newsletter (HTML newsletter)
   - Subject: Supporting {{company_name}}’s next stage of hiring
   - Button: Share Your Hiring Requirements → https://enter.careers/#what-building-section

Find a time to connect and Let's Connect were removed. Greeting {{First Name}} was mapped to supported {{first_name}}. The supplied wording, Dikshita Verma signature and statistics were retained. No destination was invented. Unsubscribe injection remains the responsibility of the existing delivery service; no static or fake unsubscribe URL was inserted into the templates.

approved-templates.json records the approved definitions. template-1-preview.html and template-2-preview.html are local preview artifacts with unresolved merge fields; actual recipient previews merge first_name and company_name through existing validation. UI screenshots show the active list and each template editor/preview.

Validation: complete isolated backend suite, 253 tests passed. The new test saves and previews both definitions through existing APIs with AI calls blocked and global pause ON; it checks merged content, exact CTA destinations, absence of meeting buttons, unchanged drafts/approvals and no outbound records. Browser verification confirmed both templates are visible in the real workspace and each layout preview displays the correct subject, content and single button. Previewing did not modify the templates.

Preservation: the add operation compared every stored draft, approval, campaign and outbound record before/after, with no changes. All 16 original drafts and 8 approvals also pass the original hash check; Together AI remains approved at revision 2. The three previous templates remain archived and unchanged. No campaign was assigned a new template.

Safety: global pause ON; real sending OFF. No paid API calls, real emails, provider credits, DNS changes, deployment or push. Existing public unsubscribe/live-delivery configuration dependencies remain outside this content change.

## Separate hiring version

The user clarified that both supplied templates must remain unchanged, and requested an additional hiring template in the same format. Automatic approval review rejected the preceding attempt to revise the originals before that command executed. Neither the saved originals nor approved-templates.json was changed by that rejected action.

Added a third template: ENTER · Hiring — Recruitment partnership, subject Helping {{company_name}} find the right talent. It retains the second template's HTML structure, signature, statistics and Share Your Hiring Requirements CTA/link. Only the opening fundraise paragraph is replaced with: I noticed you’re hiring and wanted to introduce ENTER as a potential recruitment partner. This template is intended for verified hiring opportunities.

The new definition is stored separately in hiring-template.json; original definitions remain untouched. Serializer validation, supported merge-field resolution and the live app's read-only preview succeeded. The save transaction compared all pre-existing template, email draft, approval, campaign and outbound fields before/after; none changed. No campaign was assigned the new template. Global pause ON; real sending OFF. No providers called. Screenshot: hiring-preview.png.
