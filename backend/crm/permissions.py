from rest_framework.permissions import BasePermission
class ActiveOutreachUser(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user.is_authenticated and request.user.is_active and request.user.role in ['admin', 'bd'])
    def has_object_permission(self, request, view, obj):
        if request.user.is_administrator:
            return True
        if hasattr(obj,'draft'):
            return obj.draft.recipient.campaign.owner_id == request.user.pk and obj.draft.recipient.contact.company.owner_id == request.user.pk
        if hasattr(obj,'message'):
            return obj.message.draft.recipient.campaign.owner_id == request.user.pk and obj.message.draft.recipient.contact.company.owner_id == request.user.pk
        if hasattr(obj,'campaign') and hasattr(obj,'contact'):
            return obj.campaign.owner_id == request.user.pk and obj.contact.company.owner_id == request.user.pk
        if hasattr(obj, 'recipient'):
            return obj.recipient.campaign.owner_id == request.user.pk and obj.recipient.contact.company.owner_id == request.user.pk
        owner_id = obj.owner_id if hasattr(obj, 'owner_id') else obj.company.owner_id
        return owner_id == request.user.pk
