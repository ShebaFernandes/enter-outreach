"""Campaign audience configuration only. No email send or queue operation exists."""
from django.db import transaction
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from .models import Campaign, CampaignRecipient, Contact, Company, BusinessSignal
from .selectors import visible
from .services import audit

SIGNAL_FOR_CAMPAIGN = {'funding':'funding','active_hiring':'niche_hiring','reactivation':'reactivation',
                       'hard_to_fill':'long_open','leadership':'leadership','india_expansion':'india_expansion'}

def eligible_contacts(actor, campaign):
    if campaign.kind == 'talent':
        return Contact.objects.none()
    qs = visible(Contact.objects.select_related('company'), actor).exclude(email_verification_status='invalid')
    # Conservative: do not route talent-trigger companies through another campaign type.
    qs = qs.exclude(company__signals__kind='talent')
    if campaign.kind in SIGNAL_FOR_CAMPAIGN:
        qs = qs.filter(company__signals__kind=SIGNAL_FOR_CAMPAIGN[campaign.kind])
    return qs.distinct()

class CampaignSerializer(serializers.ModelSerializer):
    recipient_count = serializers.IntegerField(read_only=True)
    class Meta:
        model = Campaign
        fields = ['id','name','kind','frequency','status','follow_up_days','owner','recipient_count','created_at','updated_at']
        read_only_fields = ['id','status','owner','created_at','updated_at']
    def validate_follow_up_days(self, value):
        if not isinstance(value,list) or len(value)>5 or any(type(day) is not int or day<1 or day>90 for day in value) or len(value)!=len(set(value)):
            raise ValidationError('Use up to five distinct whole-day offsets between 1 and 90.')
        return sorted(value)
    def validate(self, attrs):
        if 'status' in self.initial_data:
            raise ValidationError({'status':'Use pause/resume actions; campaigns start in draft.'})
        if self.instance and attrs.get('kind',self.instance.kind) != self.instance.kind:
            raise ValidationError({'kind':'Campaign type cannot change after creation.'})
        if not self.instance and 'frequency' not in attrs:
            attrs['frequency'] = {'funding':'daily','active_hiring':'daily','reactivation':'monthly'}.get(attrs.get('kind'),'once')
        return attrs

class RecipientSerializer(serializers.ModelSerializer):
    company_name = serializers.CharField(source='contact.company.name',read_only=True)
    contact_name = serializers.CharField(source='contact.name',read_only=True)
    email_verification_status = serializers.CharField(source='contact.email_verification_status',read_only=True)
    class Meta:
        model = CampaignRecipient
        fields = ['id','contact','email','company_name','contact_name','email_verification_status','created_at']

class RecipientInput(serializers.Serializer):
    contacts = serializers.ListField(child=serializers.UUIDField(), min_length=1, max_length=100)

@transaction.atomic
def enroll(campaign_id, actor, contact_ids):
    campaign = Campaign.objects.select_for_update().get(pk=campaign_id)
    if not actor.is_administrator and campaign.owner_id != actor.pk:
        raise PermissionDenied()
    if campaign.kind == 'talent':
        raise ValidationError('Candidate-based outreach is disabled until consent safeguards are implemented.')
    ids = set(contact_ids)
    # Lock companies so concurrent reassignment cannot admit an out-of-scope contact.
    company_ids = Contact.objects.filter(pk__in=ids).values_list('company_id',flat=True)
    list(Company.objects.select_for_update().filter(pk__in=company_ids).order_by('pk'))
    contacts = list(eligible_contacts(actor,campaign).filter(pk__in=ids).order_by('pk'))
    if len(contacts)!=len(ids):
        raise ValidationError('Some contacts are unavailable, invalid, outside scope or do not match this campaign trigger.')
    created = 0
    for contact in contacts:
        email = contact.email.strip().lower()
        if CampaignRecipient.objects.filter(campaign=campaign, contact=contact).exists() or CampaignRecipient.objects.filter(campaign=campaign,email__iexact=email).exists():
            continue
        CampaignRecipient.objects.create(campaign=campaign,contact=contact,email=email)
        created += 1
    audit(actor,'campaign_enroll',campaign,{'added':created,'duplicates':len(ids)-created})
    return {'added':created,'duplicates':len(ids)-created}

@transaction.atomic
def change_status(campaign_id,actor,target):
    campaign = Campaign.objects.select_for_update().get(pk=campaign_id)
    if not actor.is_administrator and campaign.owner_id != actor.pk:
        raise PermissionDenied()
    if target=='active' and campaign.kind=='talent':
        raise ValidationError('Candidate-based outreach remains disabled.')
    if target=='active' and not campaign.recipients.exists():
        raise ValidationError('Select at least one recipient before activating a campaign.')
    previous=campaign.status
    campaign.status=target
    campaign.save(update_fields=['status','updated_at'])
    audit(actor,'campaign_'+target,campaign,{'from':previous,'sending_enabled':False})
    return campaign
