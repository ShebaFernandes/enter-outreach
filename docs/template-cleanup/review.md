# Template UI cleanup

Templates now uses a compact three-column table: template name/type, subject and explicit Preview/Edit actions. The unnecessary creation button, filter and count footer remain removed. Mobile rows stack without horizontal overflow.

Template dialogs open in Preview mode. The subject and template name stay separate from the email body. Edit mode keeps the existing name, type, subject, rich HTML editor and CTA fields; Button and Mail merge variables are collapsed by default. Preview is automatic through the existing read-only preview API. Save changes is disabled until content changes. Closing an edited template requests confirmation instead of silently dropping changes.

Validation: TypeScript/Vite build passed. Browser checked both approved templates, desktop preview/edit, live preview of temporary unsaved text, collapsed CTA and merge controls and mobile at 390×844. Mobile page width 390px, dialog width 374px. The native unsaved-discard confirmation could not be fully inspected through browser automation; the temporary test tab was closed without saving. The other mobile editor was closed normally without changes. No Save action or provider request was invoked.

Read-only database checks confirm both active manager templates exactly match approved-templates.json. All 16 original drafts and 8 approvals remain unchanged; Together AI remains approved at revision 2. Global pause ON and real sending OFF. No backend, campaign or delivery behavior was changed by this UI cleanup.

Screenshots: list-desktop.png, preview-desktop.png, editor-desktop.png, list-mobile.png, preview-mobile.png.
