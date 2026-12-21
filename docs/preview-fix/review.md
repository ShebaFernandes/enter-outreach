# Preview refresh fix

The user applied the separate hiring template to Together AI. Read-only inspection confirmed the complete merged HTML and CTA were stored at Draft revision 3; the historical revision 2 approval remains intact. Opening the saved email in a fresh dialog displayed its body, indicating that the blank display was a preview refresh issue rather than content loss.

The composer previously kept the sandboxed preview iframe mounted while Edit was displayed and updated that existing frame after template application. The composer now mounts the preview only in Preview mode and keys it by draft ID/revision. The shared preview iframe is keyed by its actual document content and remote-image preference, so changing the document creates a fresh frame. The sandbox, content security policy, remote-image opt-in and backend approval/sending logic are unchanged.

Validation: TypeScript/Vite build passed. Isolated database-backed browser regression applied hiring → founder → hiring templates in succession and asserted visible message text inside each new iframe without closing or refreshing. No preview iframe remains mounted while editing. Mobile Preview/Edit toggling also showed the body. The isolated fixture asserted final Draft revision 4, retained historical approval, correct merged greeting and CTA, zero outbound messages and global pause ON; test passed and the disposable database was removed.

The fix made no real-workspace writes. Fingerprints of every draft, approval, template, campaign and outbound record matched before/after. Together AI remains the user's current Draft revision 3; no automatic restoration or approval was performed. Real sending OFF and global pause ON. No paid provider requests or real emails. Temporary mock frontend stopped.
