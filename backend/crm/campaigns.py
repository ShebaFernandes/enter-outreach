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
    qs = visible(Contact.objects.select_related('company'), actor).filter(company__canonical_company__isnull=True).exclude(email_verification_status='invalid')
    # Conservative: do not route talent-trigger companies through another campaign type.
    qs = qs.exclude(company__signals__kind='talent')
    if campaign.kind in SIGNAL_FOR_CAMPAIGN:
        qs = qs.filter(company__signals__kind=SIGNAL_FOR_CAMPAIGN[campaign.kind],company__signals__is_active=True)
    return qs.distinct()

class CampaignSerializer(serializers.ModelSerializer):
    recipient_count = serializers.IntegerField(read_only=True)
    class Meta:
        model = Campaign
        fields = ['id','name','kind','frequency','status','follow_up_days','email_template','next_run_at','last_run_at','schedule_anchor_at','run_history','owner','recipient_count','created_at','updated_at']
        read_only_fields = ['id','status','next_run_at','last_run_at','schedule_anchor_at','run_history','owner','created_at','updated_at']
    def validate_follow_up_days(self, value):
        if not isinstance(value,list) or len(value)>5 or any(type(day) is not int or day<1 or day>90 for day in value) or len(value)!=len(set(value)):
            raise ValidationError('Use up to five distinct whole-day offsets between 1 and 90.')
        return sorted(value)
    def validate(self, attrs):
        template=attrs.get('email_template')
        if template and template.is_archived:raise ValidationError({'email_template':'This template has been archived. Choose an active template.'})
        if template and not self.context['request'].user.is_administrator and template.owner_id!=self.context['request'].user.pk:raise ValidationError({'email_template':'Template is outside your workspace.'})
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
    from django.utils import timezone
    campaign.status=target
    campaign.schedule_anchor_at=campaign.schedule_anchor_at or timezone.now()
    campaign.next_run_at=(campaign.next_run_at or timezone.now()) if target=='active' else None
    campaign.save(update_fields=['status','next_run_at','schedule_anchor_at','updated_at'])
    audit(actor,'campaign_'+target,campaign,{'from':previous,'sending_enabled':False})
    return campaign

@transaction.atomic
def tick_campaign(campaign_id):
    """Prepare new eligible audiences only: never calls providers, AI, queues or sends."""
    from django.utils import timezone
    from .models import DeliverySettings,EmailDraft,Lead,Suppression
    from .email_services import generate_draft,review_errors,build_context
    from .discovery import next_due
    from .delivery import global_settings
    now=timezone.now()
    if global_settings(lock=True).paused:return None
    campaign=Campaign.objects.select_for_update(skip_locked=True).select_related('owner').filter(pk=campaign_id).first()
    if not campaign or campaign.status!='active' or not campaign.owner.is_active or not campaign.next_run_at or campaign.next_run_at>now:return None
    campaign.schedule_anchor_at=campaign.schedule_anchor_at or now
    # All work is local and atomic. Crash rolls back both enrollment and due-date update.
    result={'at':now.isoformat(),'scheduled_for':campaign.next_run_at.isoformat(),'added':0,'drafts':0,'skipped':0,'state':'completed'}
    candidates=eligible_contacts(campaign.owner,campaign).filter(decision_maker_confirmed=True,
        email_verification_status__in=['verified','mock_verified'],company__leads__status='qualified').exclude(
        email__in=Suppression.objects.values('email')).order_by('id').distinct()
    from django.db.models import Exists,OuterRef
    candidates=candidates.annotate(previous_enrollment=Exists(CampaignRecipient.objects.filter(email__iexact=OuterRef('email'))),suppressed=Exists(Suppression.objects.filter(email__iexact=OuterRef('email')))).filter(previous_enrollment=False,suppressed=False)
    def current_real_contact(contact):
        if (contact.company.domain or '').endswith('.example'):return True
        from .normalization import outreach_company_allowed
        from .contact_providers import fresh_verification
        from .opportunities import current_signal_query
        target=SIGNAL_FOR_CAMPAIGN.get(campaign.kind)
        signals=BusinessSignal.objects.filter(company=contact.company,evidence__verification_status='verified',evidence__verified_at__isnull=False).filter(current_signal_query())
        if target:signals=signals.filter(kind=target)
        return bool(outreach_company_allowed(contact.company) and fresh_verification(contact) and signals.exists())
    for contact in candidates.select_related('company')[:100]:
        if not current_real_contact(contact):result['skipped']+=1;continue
        email=contact.email.strip().lower()
        if CampaignRecipient.objects.filter(email__iexact=email).exists():result['skipped']+=1;continue
        # Current reviewed evidence is required; old/unreviewed discoveries cannot enter outreach.
        if not BusinessSignal.objects.filter(company=contact.company,is_active=True,evidence__verification_status='verified',evidence__verified_at__isnull=False).exists():
            result['skipped']+=1;continue
        if campaign.kind=='reactivation' and not contact.company.is_previous_client:result['skipped']+=1;continue
        context=build_context(CampaignRecipient(campaign=campaign,contact=contact,email=email),campaign.owner,{})
        target=SIGNAL_FOR_CAMPAIGN.get(campaign.kind)
        if target and not any(f['kind']==target for f in context['verified_signals']):result['skipped']+=1;continue
        enrolled=enroll(campaign.pk,campaign.owner,[contact.pk]);result['added']+=enrolled['added']
        recipient=CampaignRecipient.objects.get(campaign=campaign,contact=contact)
        # No automatic paid generation. A selected reusable template can prepare a draft only.
        if campaign.email_template_id:
            draft,_=generate_draft(campaign.owner,recipient.pk,campaign.email_template_id)
            if review_errors(draft,campaign.owner,require_pending=False):raise ValidationError('Campaign template/evidence requires review.')
            result['drafts']+=1
    if campaign.email_template_id:
        pending=campaign.recipients.filter(contact_id__in=eligible_contacts(campaign.owner,campaign).values('pk'),contact__company__leads__status='qualified',contact__decision_maker_confirmed=True).exclude(email_drafts__isnull=False).distinct().order_by('id')
        for recipient in pending.select_related('contact__company')[:100-result['drafts']]:
            if not current_real_contact(recipient.contact):result['skipped']+=1;continue
            if Suppression.objects.filter(email__iexact=recipient.email).exists() or recipient.reply_status!='no_reply':continue
            if EmailDraft.objects.filter(recipient__email__iexact=recipient.email).exclude(recipient=recipient).exists():continue
            draft,_=generate_draft(campaign.owner,recipient.pk,campaign.email_template_id)
            if review_errors(draft,campaign.owner,require_pending=False):raise ValidationError('Campaign template/evidence requires review.')
            result['drafts']+=1
    campaign.last_run_at=now
    campaign.next_run_at=None if campaign.frequency=='once' else campaign_next_due(campaign,now)
    campaign.run_history=campaign.run_history+[result]
    campaign.save(update_fields=['last_run_at','next_run_at','schedule_anchor_at','run_history','updated_at'])
    audit(campaign.owner,'campaign_run',campaign,result)
    return result


def campaign_scheduler_tick(limit=25):
    from django.utils import timezone
    from .delivery import global_settings
    # Global pause prevents preparation as well as delivery in the real workspace.
    if global_settings().paused:return 0
    ids=list(Campaign.objects.filter(status='active',owner__is_active=True,next_run_at__lte=timezone.now()).order_by('next_run_at','id').values_list('pk',flat=True)[:limit])
    processed=0
    for pk in ids:
        try:processed+=int(tick_campaign(pk) is not None)
        except Exception:
            # Persist failure and advance the due time; never spin or call paid providers on retry.
            from .discovery import next_due
            with transaction.atomic():
                global_settings(lock=True)
                c=Campaign.objects.select_for_update().get(pk=pk)
                if c.status!='active' or not c.next_run_at or c.next_run_at>timezone.now():continue
                now=timezone.now();result={'at':now.isoformat(),'state':'failed','detail':'Preparation failed; review campaign configuration. No email queued or sent.'}
                c.run_history=c.run_history+[result];c.last_run_at=now;c.next_run_at=None if c.frequency=='once' else campaign_next_due(c,now);c.save()
                audit(c.owner,'campaign_run_failed',c,result)
    return processed

def campaign_next_due(campaign,now):
    import calendar
    from zoneinfo import ZoneInfo
    from django.conf import settings
    from .discovery import next_due
    local=now.astimezone(ZoneInfo(settings.OUTREACH_DAY_TIME_ZONE))
    anchor=(campaign.schedule_anchor_at or now).astimezone(local.tzinfo)
    due=next_due(local,campaign.frequency)
    if campaign.frequency=='monthly':due=due.replace(day=min(anchor.day,calendar.monthrange(due.year,due.month)[1]))
    return due.replace(hour=anchor.hour,minute=anchor.minute,second=anchor.second,microsecond=anchor.microsecond)
