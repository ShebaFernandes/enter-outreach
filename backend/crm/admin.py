from django.contrib import admin
from .models import Company, Contact, Evidence, BusinessSignal, Lead, LeadStatusHistory, AuditEvent, Campaign, CampaignRecipient, DiscoverySchedule, EmailTemplate, EmailDraft, EmailApproval, EmailAccount, DeliverySettings, OutboundMessage, InboxReply, Suppression, Notification, AIUsage, ProviderUsage

class ReadOnlyAdmin(admin.ModelAdmin):
    """Business edits go through audited API services, not generic admin saves."""
    def has_add_permission(self, request): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False
    def has_view_permission(self, request, obj=None): return request.user.is_superuser
for model in [Company, Contact, Evidence, BusinessSignal, Lead, LeadStatusHistory, AuditEvent, Campaign, CampaignRecipient, DiscoverySchedule, EmailTemplate, EmailDraft, EmailApproval, EmailAccount, DeliverySettings, OutboundMessage, InboxReply, Suppression, Notification, AIUsage, ProviderUsage]:
    admin.site.register(model, ReadOnlyAdmin)
admin.site.site_header = 'ENTER Outreach Administration'
