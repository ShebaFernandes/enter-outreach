import uuid
from django.conf import settings
from django.db import models
from django.db.models.functions import Lower
from django.core.exceptions import ValidationError
from django.utils import timezone
from .normalization import normalize_domain

class Record(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    class Meta:
        abstract = True

class Company(Record):
    # A retained duplicate is history, not another operational company. Its child
    # records and original identifiers remain intact; reconciliation never deletes.
    canonical_company = models.ForeignKey('self', null=True, blank=True, on_delete=models.PROTECT, related_name='identity_aliases')
    is_previous_client = models.BooleanField(default=False)
    greenhouse_board = models.CharField(max_length=100, blank=True)
    lever_board = models.CharField(max_length=100, blank=True)
    name = models.CharField(max_length=200)
    domain = models.CharField(max_length=253, unique=True, null=True, blank=True)
    country = models.CharField(max_length=100, blank=True)
    sector = models.CharField(max_length=100, blank=True)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='companies')
    class Meta:
        constraints = [models.CheckConstraint(condition=~models.Q(id=models.F('canonical_company')), name='company_not_own_alias')]
    def save(self, *args, **kwargs):
        self.domain = normalize_domain(self.domain)
        super().save(*args, **kwargs)
    def __str__(self):
        return self.name

class Contact(Record):
    source = models.CharField(max_length=200, blank=True)
    source_url = models.URLField(max_length=1000, blank=True)
    decision_maker_confirmed = models.BooleanField(default=False)
    email_verified_at = models.DateTimeField(null=True, blank=True)
    email_verification_provider = models.CharField(max_length=50, blank=True)
    email_verification_status = models.CharField(max_length=20, default='unverified', choices=[
        ('unverified', 'Unverified'), ('mock_verified', 'Mock verified'),
        ('verified', 'Verified'), ('accept_all', 'Accept all'), ('invalid', 'Invalid'), ('unknown', 'Unknown')])
    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name='contacts')
    name = models.CharField(max_length=200)
    title = models.CharField(max_length=200, blank=True)
    email = models.EmailField()
    class Meta:
        constraints = [models.UniqueConstraint(Lower('email'), 'company', name='unique_company_email')]
    def save(self, *args, **kwargs):
        self.email = self.email.strip().lower()
        previous=type(self).objects.filter(pk=self.pk).values_list('email',flat=True).first() if self.pk else None
        if previous is not None and previous.lower()!=self.email:
            self.email_verification_status='unverified';self.email_verification_provider='';self.email_verified_at=None
            if kwargs.get('update_fields'):kwargs['update_fields']=list(set(kwargs['update_fields'])|{'email_verification_status','email_verification_provider','email_verified_at'})
        super().save(*args, **kwargs)

class Evidence(Record):
    published_at = models.DateTimeField(null=True, blank=True)
    class Verification(models.TextChoices):
        UNVERIFIED = 'unverified', 'Unverified'
        VERIFIED = 'verified', 'Verified'
        REJECTED = 'rejected', 'Rejected'
    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name='evidence')
    source = models.CharField(max_length=200)
    source_url = models.URLField(max_length=1000)
    excerpt = models.TextField(max_length=10000)
    detected_at = models.DateTimeField(default=timezone.now)
    verification_status = models.CharField(max_length=12, choices=Verification.choices, default=Verification.UNVERIFIED)
    verified_at = models.DateTimeField(null=True, blank=True)
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True)
    class Meta:
        constraints = [models.CheckConstraint(condition=(
            models.Q(verification_status='verified', verified_at__isnull=False, verified_by__isnull=False) |
            models.Q(verification_status__in=['unverified', 'rejected'], verified_at__isnull=True, verified_by__isnull=True)
        ), name='evidence_verification_consistency')]

class BusinessSignal(Record):
    class Kind(models.TextChoices):
        FUNDING = 'funding', 'New funding'
        NICHE_HIRING = 'niche_hiring', 'Niche AI/engineering hiring'
        LONG_OPEN = 'long_open', 'Role open over 30 days'
        LEADERSHIP = 'leadership', 'Leadership appointment'
        INDIA_EXPANSION = 'india_expansion', 'India expansion'
        REACTIVATION = 'reactivation', 'Previous client hiring again'
        TALENT = 'talent', 'Consented talent spotlight'
    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name='signals')
    evidence = models.ForeignKey(Evidence, on_delete=models.PROTECT, related_name='signals')
    kind = models.CharField(max_length=20, choices=Kind.choices)
    summary = models.CharField(max_length=1000)
    provider = models.CharField(max_length=40, blank=True)
    provider_id = models.CharField(max_length=200, blank=True)
    source_key = models.CharField(max_length=64, editable=False, default='')
    decision_maker = models.ForeignKey(Contact, null=True, blank=True, on_delete=models.PROTECT, related_name='signals')
    detected_at = models.DateTimeField(default=timezone.now)
    candidate_consent_reference = models.CharField(max_length=200, blank=True)
    first_seen_at = models.DateTimeField(null=True, blank=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    candidate_consent_expires_at = models.DateTimeField(null=True, blank=True)
    candidate_consent_revoked = models.BooleanField(default=False)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['company', 'kind', 'source_key'], name='unique_company_signal_source'), models.CheckConstraint(condition=models.Q(kind__in=['funding','niche_hiring','long_open','leadership','india_expansion','reactivation','talent']), name='valid_signal_kind')]
    def clean(self):
        if self.evidence_id and self.company_id != self.evidence.company_id:
            raise ValidationError({'evidence': 'Evidence must belong to the same company.'})
        if self.decision_maker_id and self.decision_maker.company_id != self.company_id:
            raise ValidationError({'decision_maker': 'Contact must belong to the same company.'})
    def save(self, *args, **kwargs):
        from .normalization import source_key
        self.source_key = source_key(self.evidence.source_url)
        super().save(*args, **kwargs)

class Lead(Record):
    class Status(models.TextChoices):
        DISCOVERED = 'discovered', 'Discovered'
        QUALIFYING = 'qualifying', 'Qualifying'
        QUALIFIED = 'qualified', 'Qualified'
        DISQUALIFIED = 'disqualified', 'Disqualified'
    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name='leads')
    contact = models.ForeignKey(Contact, on_delete=models.PROTECT, null=True, blank=True, related_name='leads')
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='leads')
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DISCOVERED)
    score = models.PositiveSmallIntegerField(default=0)
    score_breakdown = models.JSONField(default=dict, blank=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['company'], name='one_foundation_lead_per_company'),
            models.CheckConstraint(condition=models.Q(score__lte=100), name='lead_score_max_100'),
            models.CheckConstraint(condition=models.Q(status__in=['discovered','qualifying','qualified','disqualified']), name='valid_lead_status')]
    def clean(self):
        if self.contact_id and self.contact.company_id != self.company_id:
            raise ValidationError({'contact': 'Contact must belong to the same company.'})
        if self.owner_id and self.company.owner_id != self.owner_id:
            raise ValidationError({'owner': 'Lead and company ownership must match.'})

class LeadStatusHistory(Record):
    lead = models.ForeignKey(Lead, on_delete=models.PROTECT, related_name='status_history')
    from_status = models.CharField(max_length=20, blank=True)
    to_status = models.CharField(max_length=20)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    reason = models.CharField(max_length=1000)

class AuditEvent(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    action = models.CharField(max_length=100)
    entity_type = models.CharField(max_length=100)
    entity_id = models.CharField(max_length=100)
    metadata = models.JSONField(default=dict)
    class Meta:
        ordering = ['-created_at']

class DiscoverySchedule(Record):
    owner = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='discovery_schedule')
    enabled = models.BooleanField(default=False)
    frequency = models.CharField(max_length=10, choices=[('daily', 'Daily'), ('weekly', 'Weekly'), ('monthly', 'Monthly')], default='daily')
    next_run_at = models.DateTimeField(default=timezone.now)
    last_run_at = models.DateTimeField(null=True, blank=True)
    last_result = models.JSONField(default=dict, blank=True)

class Campaign(Record):
    class Kind(models.TextChoices):
        FUNDING = 'funding', 'Newly funded startups'
        HIRING = 'active_hiring', 'Active hiring companies'
        REACTIVATION = 'reactivation', 'Dormant client reactivation'
        HARD_TO_FILL = 'hard_to_fill', 'Hard-to-fill positions'
        LEADERSHIP = 'leadership', 'New CTO appointments'
        INDIA = 'india_expansion', 'India expansion'
        TALENT = 'talent', 'Exceptional talent outreach (disabled)'
        NEWSLETTER = 'newsletter', 'Newsletters'
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='campaigns')
    name = models.CharField(max_length=200)
    kind = models.CharField(max_length=20, choices=Kind.choices)
    frequency = models.CharField(max_length=10, choices=[('once','Once'),('daily','Daily'),('weekly','Weekly'),('monthly','Monthly')], default='once')
    status = models.CharField(max_length=10, choices=[('draft','Draft'),('active','Active'),('paused','Paused')], default='draft')
    follow_up_days = models.JSONField(default=list, blank=True)
    next_run_at = models.DateTimeField(null=True, blank=True, db_index=True)
    last_run_at = models.DateTimeField(null=True, blank=True)
    schedule_anchor_at = models.DateTimeField(null=True, blank=True)
    email_template = models.ForeignKey('EmailTemplate', null=True, blank=True, on_delete=models.PROTECT)
    run_history = models.JSONField(default=list, blank=True)
    class Meta:
        constraints = [models.CheckConstraint(condition=~models.Q(kind='talent', status='active'), name='talent_campaign_never_active'),
                       models.CheckConstraint(condition=models.Q(status__in=['draft','active','paused']), name='campaign_valid_status')]

class CampaignRecipient(Record):
    reply_status = models.CharField(max_length=30,default='no_reply')
    meeting_status = models.CharField(max_length=15,default='none',choices=[('none','None'),('requested','Requested'),('scheduled','Scheduled'),('completed','Completed'),('cancelled','Cancelled')])
    meeting_at = models.DateTimeField(null=True,blank=True)
    conversion_status = models.CharField(max_length=12,default='none',choices=[('none','Not converted'),('converted','Converted'),('lost','Lost')])
    converted_at = models.DateTimeField(null=True,blank=True)
    conversation_note = models.CharField(max_length=1000,blank=True)
    campaign = models.ForeignKey(Campaign, on_delete=models.PROTECT, related_name='recipients')
    contact = models.ForeignKey(Contact, on_delete=models.PROTECT, related_name='campaign_recipients')
    email = models.EmailField()
    # Snapshot survives changes to the contact's email. Cadence never recreates recipients.
    class Meta:
        constraints = [models.UniqueConstraint('campaign', Lower('email'), name='unique_campaign_recipient_email'),
                       models.UniqueConstraint(fields=['campaign','contact'], name='unique_campaign_contact')]

class EmailTemplate(Record):
    is_archived = models.BooleanField(default=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='email_templates')
    name = models.CharField(max_length=200)
    kind = models.CharField(max_length=12, choices=[('outreach','Outreach'),('newsletter','Newsletter')], default='outreach')
    subject = models.CharField(max_length=250)
    body_html = models.TextField(max_length=50000)
    cta_label = models.CharField(max_length=100, blank=True)
    cta_url = models.URLField(max_length=1000, blank=True)

class EmailDraft(Record):
    recipient = models.ForeignKey(CampaignRecipient, on_delete=models.PROTECT, related_name='email_drafts')
    in_reply_to = models.ForeignKey('InboxReply', null=True, blank=True, on_delete=models.PROTECT, related_name='response_drafts')
    step = models.PositiveSmallIntegerField(default=0)
    template = models.ForeignKey(EmailTemplate, on_delete=models.PROTECT, null=True, blank=True)
    subject = models.CharField(max_length=250)
    body_html = models.TextField(max_length=50000)
    cta_label = models.CharField(max_length=100, blank=True)
    cta_url = models.URLField(max_length=1000, blank=True)
    status = models.CharField(max_length=12, choices=[('draft','Draft'),('pending','Pending approval'),('approved','Approved'),('rejected','Rejected'),('cancelled','Cancelled')], default='draft')
    revision = models.PositiveIntegerField(default=1)
    context_snapshot = models.JSONField(default=dict)
    generation_inputs = models.JSONField(default=dict)
    provider = models.CharField(max_length=20, default='mock')
    usage = models.JSONField(default=dict, blank=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['recipient','step'],condition=models.Q(in_reply_to__isnull=True),name='unique_recipient_draft_step'), models.UniqueConstraint(fields=['in_reply_to'],condition=models.Q(in_reply_to__isnull=False),name='unique_reply_response_draft'), models.CheckConstraint(condition=models.Q(status__in=['draft','pending','approved','rejected','cancelled']), name='draft_valid_status'),
                       models.CheckConstraint(condition=models.Q(revision__gte=1), name='draft_positive_revision')]

class AIUsage(Record):
    """One durable reservation per attempted paid draft; never stores prompts or keys."""
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    recipient = models.ForeignKey(CampaignRecipient, on_delete=models.PROTECT)
    reply = models.OneToOneField('InboxReply',null=True,blank=True,on_delete=models.PROTECT,related_name='ai_usage')
    model = models.CharField(max_length=100)
    state = models.CharField(max_length=12, default='reserved', choices=[('reserved','Reserved'),('succeeded','Succeeded'),('uncertain','Uncertain'),('cancelled','Not attempted')])
    reserved_cost = models.DecimalField(max_digits=12, decimal_places=8)
    estimated_cost = models.DecimalField(max_digits=12, decimal_places=8, null=True)
    input_tokens = models.PositiveIntegerField(null=True)
    output_tokens = models.PositiveIntegerField(null=True)
    thinking_tokens = models.PositiveIntegerField(null=True)
    http_status = models.PositiveSmallIntegerField(null=True)
    note = models.CharField(max_length=250, blank=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['recipient'], condition=models.Q(state='reserved'), name='one_active_ai_request_per_recipient'),
                       models.CheckConstraint(condition=models.Q(reserved_cost__gte=0), name='ai_reservation_nonnegative')]

class EmailApproval(Record):
    draft = models.ForeignKey(EmailDraft, on_delete=models.PROTECT, related_name='approvals')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    revision = models.PositiveIntegerField()
    decision = models.CharField(max_length=10, choices=[('approved','Approved'),('rejected','Rejected')])
    reason = models.CharField(max_length=1000, blank=True)
    content_snapshot = models.JSONField(default=dict)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['draft','revision'], name='one_decision_per_draft_revision')]

class EmailAccount(Record):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='email_accounts')
    email = models.EmailField(unique=True)
    display_name = models.CharField(max_length=150)
    provider = models.CharField(max_length=10, choices=[('mock','Mock Gmail'),('gmail','Gmail')], default='mock')
    connected = models.BooleanField(default=True)
    daily_limit = models.PositiveIntegerField(default=20)
    encrypted_tokens = models.TextField(blank=True)
    last_sync_at = models.DateTimeField(null=True, blank=True)
    sync_error = models.CharField(max_length=300, blank=True)
    class Meta:
        constraints = [models.UniqueConstraint(Lower('email'), name='unique_email_account_ci'),
                       models.CheckConstraint(condition=models.Q(daily_limit__gte=1,daily_limit__lte=1000),name='email_account_limit_bounds')]

class DeliverySettings(models.Model):
    discovery_state = models.JSONField(default=dict, blank=True)
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    paused = models.BooleanField(default=True)
    daily_limit = models.PositiveIntegerField(default=100)
    cooldown_days = models.PositiveSmallIntegerField(default=7)
    updated_at = models.DateTimeField(auto_now=True)
    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(id=1),name='delivery_settings_singleton'),
                       models.CheckConstraint(condition=models.Q(daily_limit__gte=1,daily_limit__lte=1000),name='global_limit_bounds')]

class OutboundMessage(Record):
    draft = models.OneToOneField(EmailDraft, on_delete=models.PROTECT, related_name='delivery')
    account = models.ForeignKey(EmailAccount, on_delete=models.PROTECT, related_name='messages')
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    state = models.CharField(max_length=20, default='queued', choices=[
        ('awaiting_approval','Awaiting approval'),('queued','Queued'),('sending','Sending'),
        ('sent','Sent'),('retry','Retry scheduled'),('failed','Failed'),('ambiguous','Needs reconciliation'),('cancelled','Cancelled')])
    due_at = models.DateTimeField(default=timezone.now, db_index=True)
    approved_revision = models.PositiveIntegerField(null=True, blank=True)
    approved_content = models.JSONField(default=dict, blank=True)
    rendered_html = models.TextField(blank=True)
    content_hash = models.CharField(max_length=64, blank=True)
    provider_message_id = models.CharField(max_length=200, blank=True)
    provider_thread_id = models.CharField(max_length=200, blank=True)
    rfc_message_id = models.CharField(max_length=250, unique=True)
    sent_at = models.DateTimeField(null=True, blank=True, db_index=True)
    claimed_at = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    attempt_log = models.JSONField(default=list, blank=True)
    last_error = models.CharField(max_length=500, blank=True)
    simulated = models.BooleanField(default=True)
    mock_outcome = models.CharField(max_length=20, default='success', choices=[('success','Success'),('transient_once','Temporary rejection once'),('ambiguous','Accepted with timeout'),('permanent_failure','Permanent failure')])
    mock_receipt = models.JSONField(default=dict, blank=True)
    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(state__in=['awaiting_approval','queued','sending','sent','retry','failed','ambiguous','cancelled']),name='valid_delivery_state')]

class Suppression(Record):
    email = models.EmailField(unique=True)
    reason = models.CharField(max_length=20,choices=[('manual','Manual suppression'),('unsubscribe','Unsubscribe'),('permanent_bounce','Permanent bounce')])
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True)
    class Meta:
        constraints = [models.UniqueConstraint(Lower('email'),name='suppression_email_ci')]

class InboxReply(Record):
    class Category(models.TextChoices):
        INTERESTED='interested','Interested'
        NOT_INTERESTED='not_interested','Not interested'
        MEETING='meeting_requested','Meeting requested'
        HIRING='hiring_requirement_shared','Hiring requirement shared'
        LATER='follow_up_later','Follow up later'
        OOO='out_of_office','Out of office'
        UNSUBSCRIBE='unsubscribe','Unsubscribe'
        UNCLEAR='unclear','Unclear response'
        INFORMATION='information_requested','Information requested'
        WRONG='wrong_contact','Wrong contact'
        REVIEW='needs_review','Needs review'
    message = models.ForeignKey(OutboundMessage,on_delete=models.PROTECT,related_name='replies')
    account = models.ForeignKey(EmailAccount,on_delete=models.PROTECT)
    provider_message_id = models.CharField(max_length=200)
    provider_thread_id = models.CharField(max_length=200)
    rfc_message_id = models.CharField(max_length=250, blank=True)
    sender = models.EmailField()
    body = models.TextField(max_length=10000)
    received_at = models.DateTimeField(default=timezone.now)
    event_kind = models.CharField(max_length=20,choices=[('reply','Reply'),('permanent_bounce','Permanent bounce'),('temporary_bounce','Temporary bounce')],default='reply')
    category = models.CharField(max_length=30,choices=Category.choices,default=Category.REVIEW)
    classification_source = models.CharField(max_length=10,default='mock')
    classification_reason = models.CharField(max_length=300,blank=True)
    classification_details = models.JSONField(default=dict,blank=True)
    classification_history = models.JSONField(default=list,blank=True)
    simulated = models.BooleanField(default=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['account','provider_message_id'],name='unique_inbound_provider_message')]

class Notification(Record):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='outreach_notifications')
    reply = models.OneToOneField(InboxReply,on_delete=models.PROTECT)
    title = models.CharField(max_length=250)
    is_read = models.BooleanField(default=False)

class ProviderUsage(Record):
    """Credit reservation survives provider timeouts; no credentials or payloads stored."""
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    company = models.ForeignKey(Company, null=True, on_delete=models.PROTECT)
    provider = models.CharField(max_length=30)
    operation = models.CharField(max_length=40)
    reserved_credits = models.DecimalField(max_digits=10, decimal_places=2)
    actual_credits = models.DecimalField(max_digits=10, decimal_places=2, null=True)
    state = models.CharField(max_length=15, default='reserved')
    http_status = models.PositiveSmallIntegerField(null=True)
    detail = models.CharField(max_length=200, blank=True)

class ConversationRead(Record):
    """Workspace read state belongs to each user, independently of Gmail labels."""
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    recipient = models.ForeignKey(CampaignRecipient, on_delete=models.PROTECT, related_name='read_states')
    read_at = models.DateTimeField(null=True, blank=True)
    marked_unread = models.BooleanField(default=False)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['actor','recipient'], name='unique_conversation_reader')]
