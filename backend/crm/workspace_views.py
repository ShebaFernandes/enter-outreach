"""India-only workspace using existing discovery, drafting and delivery services."""
import csv,io
from datetime import datetime,time,timedelta
from zoneinfo import ZoneInfo
from urllib.parse import urlsplit
from django.conf import settings
from django.db import transaction
from django.db.models import Q,OuterRef,Exists,F,Case,When,Value,BooleanField,CharField
from django.db.models.functions import Lower,Trim
from django.http import HttpResponse
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError,NotFound,PermissionDenied
from .opportunity_views import OpportunitiesViewSet,OpportunitySerializer,OpportunityInput
from .opportunities import workflow
from .models import Company,CampaignRecipient,EmailDraft,InboxReply,AuditEvent
from .email_services import draft_scope,recipient_scope,submit_draft,decide
from .delivery import message_scope,global_settings,queue_draft
from .discovery import DiscoveryInput,ingest,parse_csv,import_csv
from .services import audit

from .normalization import INDIA_NAMES,india_based,normalize_domain,confirmed_india_company,US_NAMES,us_based,outreach_company_allowed
from django.core.exceptions import ValidationError as DomainValidationError
WORKSPACE_KINDS=['funding','niche_hiring','long_open','leadership','reactivation','india_expansion']

def india_companies(qs):
 from django.db.models.functions import Cast
 from django.db.models import CharField
 confirmed=AuditEvent.objects.filter(action='confirm_india_base',entity_type='crm.Company',entity_id=Cast(OuterRef('pk'),CharField()))
 return qs.annotate(base_country=Lower(Trim('country')),india_base_confirmed=Exists(confirmed)).filter(base_country__in=INDIA_NAMES,india_base_confirmed=True)

def workspace_companies(qs,verified_only=False):
 from django.db.models.functions import Cast
 from .models import BusinessSignal
 from .opportunities import current_signal_query
 us_audit=AuditEvent.objects.filter(action='confirm_us_base',entity_type='crm.Company',entity_id=Cast(OuterRef('pk'),CharField()))
 expansion=BusinessSignal.objects.filter(company_id=OuterRef('pk'),kind='india_expansion').filter(current_signal_query())
 verified=expansion.filter(evidence__verification_status='verified')
 pending_hq=AuditEvent.objects.filter(action='provider_headquarters_review',entity_type='crm.Company',entity_id=Cast(OuterRef('pk'),CharField()))
 qs=qs.annotate(base_country=Lower(Trim('country')),us_base_confirmed=Exists(us_audit),us_expansion_candidate=Exists(expansion),us_expansion_reviewed=Exists(verified),headquarters_pending=Exists(pending_hq))
 exception=Q(base_country__in=US_NAMES,us_expansion_candidate=True)
 if verified_only:exception &= Q(us_base_confirmed=True,us_expansion_reviewed=True)
 return qs.filter(Q(pk__in=india_companies(Company.objects.all()).values('pk'))|exception|(Q(country='',headquarters_pending=True) if not verified_only else Q(pk__in=[])))

def source_name(url):
 host=(urlsplit(url).hostname or '').lower()
 for domain,label in [('entrackr.com','Entrackr'),('tracxn.com','Tracxn'),('crunchbase.com','Crunchbase'),('wellfound.com','Wellfound'),('ycombinator.com','YC Jobs'),('workatastartup.com','YC Jobs')]:
  if host==domain or host.endswith('.'+domain):return label
 return 'Company / manually reviewed source'

class WorkspaceCompanySerializer(OpportunitySerializer):
 email=serializers.SerializerMethodField()
 class Meta(OpportunitySerializer.Meta):fields=OpportunitySerializer.Meta.fields+['email']
 def get_signals(self,obj):return [s for s in super().get_signals(obj) if s['kind'] in WORKSPACE_KINDS]
 def get_triggers(self,obj):return [k for k in super().get_triggers(obj) if k in WORKSPACE_KINDS]
 def get_email(self,obj):
  drafts=draft_scope(self.context['request'].user).filter(recipient__contact__company=obj,step=0,in_reply_to__isnull=True).order_by('-updated_at')
  draft=drafts.first()
  if not draft:return None
  delivery=getattr(draft,'delivery',None)
  return {'id':str(draft.pk),'status':'sent' if delivery and delivery.state=='sent' else draft.status,'recipient':str(draft.recipient_id),'campaign':str(draft.recipient.campaign_id)}

class WorkspaceViewSet(OpportunitiesViewSet):
 serializer_class=WorkspaceCompanySerializer
 def get_queryset(self):
  qs=workspace_companies(super().get_queryset()).exclude(signals__kind='talent')
  blocked=(Q(base_country__in=US_NAMES)&(~Q(us_base_confirmed=True)|~Q(us_expansion_reviewed=True)))|Q(country='',headquarters_pending=True)
  return qs.annotate(reviewed=Case(When(blocked,then=Value(False)),default=F('reviewed'),output_field=BooleanField()),ready=Case(When(blocked,then=Value(False)),default=F('ready'),output_field=BooleanField()),opportunity_status=Case(When(blocked,then=Value('needs_review')),default=F('opportunity_status'),output_field=CharField()))
 def filtered(self):
  kind=self.request.query_params.get('kind')
  if kind and kind not in WORKSPACE_KINDS:raise ValidationError('This trigger is outside the India-only workspace.')
  return super().filtered().filter(Q(signals__kind__in=WORKSPACE_KINDS)|Q(signals__isnull=True)).distinct()
 def create(self,request):
  class Input(OpportunityInput):
   country=serializers.CharField(max_length=100)
   confirm_india_base=serializers.BooleanField()
  d=Input(data=request.data);d.is_valid(raise_exception=True);values=dict(d.validated_data)
  if not values.pop('confirm_india_base') or not india_based(values['country']):raise ValidationError('Confirm that the company itself is based in India, not only hiring there.')
  if values['kind'] not in WORKSPACE_KINDS:raise ValidationError('Choose an India workspace trigger.')
  row=DiscoveryInput(data={**values,'country':'India','source':source_name(values['source_url'])});row.is_valid(raise_exception=True)
  existing=Company.objects.filter(domain=row.validated_data['domain']).first()
  if existing and not india_based(existing.country):raise ValidationError('This company has a different or unknown base. Review its country record before importing it as India-based.')
  signal,counts=ingest(row.validated_data,request.user)
  audit(request.user,'confirm_india_base',signal.company,{'source_url':values['source_url'],'confirmation':'Company base reviewed, not inferred from job location'})
  return Response({'id':str(signal.company_id),**counts},status=201 if counts['companies_created'] else 200)
 def retrieve(self,request,pk=None):
  response=super().retrieve(request,pk)
  response.data['signals']=[s for s in response.data['signals'] if s['kind'] in WORKSPACE_KINDS]
  review=AuditEvent.objects.filter(action='business_opportunity_review',entity_type='crm.Company',entity_id=str(pk)).order_by('-created_at').first()
  from .opportunities import employer_assessment
  assessment=employer_assessment(self.get_object())
  response.data['employer_assessment']=assessment
  response.data['business_review']=review.metadata if review else assessment
  return response
 @action(detail=True,methods=['patch'])
 def overview(self,request,pk=None):
  if 'country' in request.data and not india_based(request.data['country']):raise ValidationError('The workspace is restricted to India-based companies.')
  return super().overview(request,pk)
 @action(detail=False,methods=['post'],url_path='broader-discovery')
 def broader(self,request):
  from .opportunity_discovery import broader_discovery
  confirmed=serializers.BooleanField().run_validation(request.data.get('confirm_credits',False))
  return Response(broader_discovery(request.user,confirmed))
 @action(detail=False,methods=['post'],url_path='predictleads-discovery')
 def predictleads(self,request):
  class Input(serializers.Serializer):
   signal=serializers.ChoiceField(choices=['funding','hiring','leadership','expansion'])
   confirm_credits=serializers.BooleanField(default=False)
  d=Input(data=request.data);d.is_valid(raise_exception=True)
  from .predictleads import discover
  return Response(discover(request.user,d.validated_data['signal'],d.validated_data['confirm_credits']))
 @action(detail=True,methods=['post'],url_path='review-evidence')
 @transaction.atomic
 def review(self,request,pk=None):
  company=self.get_object()
  if not company.country and request.data.get('status')=='verified':
   if not request.user.is_administrator:raise PermissionDenied('Administrator headquarters review required.')
   choice=serializers.ChoiceField(choices=['India','United States']).run_validation(request.data.get('hq_country'))
   source=serializers.URLField(max_length=1000).run_validation(request.data.get('hq_source_url'))
   from .normalization import canonical_source
   try:source=canonical_source(source)
   except DomainValidationError:raise ValidationError('Use a public headquarters source URL without embedded credentials.')
   if not serializers.BooleanField().run_validation(request.data.get('confirm_headquarters',False)):raise ValidationError('Explicitly verify the company headquarters, not its job or office location.')
   if choice=='United States' and not company.signals.filter(kind='india_expansion',evidence_id=serializers.UUIDField().run_validation(request.data.get('evidence_id'))).exists():raise ValidationError('US companies require a separate actual India expansion announcement.')
   company.country=choice;company.save(update_fields=['country','updated_at'])
   audit(request.user,'confirm_india_base' if choice=='India' else 'confirm_us_base',company,{'source_url':source,'method':'Administrator headquarters review; provider search location is not headquarters'})
  if us_based(company.country) and request.data.get('status')=='verified':
   evidence_id=serializers.UUIDField().run_validation(request.data.get('evidence_id'))
   if not company.signals.filter(kind='india_expansion',evidence_id=evidence_id).exists():
    if not outreach_company_allowed(company):raise ValidationError('First verify the US headquarters and actual India expansion announcement.')
   else:
    if not serializers.BooleanField().run_validation(request.data.get('confirm_us_india_expansion',False)):raise ValidationError('Explicitly confirm US headquarters and the India expansion announcement.')
    source=serializers.URLField(max_length=1000).run_validation(request.data.get('hq_source_url'))
    from .normalization import canonical_source
    try:source=canonical_source(source)
    except DomainValidationError:raise ValidationError('Use a public headquarters source URL without embedded credentials.')
    audit(request.user,'confirm_us_base',company,{'source_url':source,'expansion_evidence':str(request.data.get('evidence_id')),'method':'Explicit administrator US headquarters and India expansion review'})
  return super().review(request,pk)
 @action(detail=True,methods=['post'],url_path='prepare-outreach')
 def prepare(self,request,pk=None):
  company=self.get_object()
  if not outreach_company_allowed(company):raise ValidationError('Review company headquarters and, for US companies, verify the India expansion exception first.')
  return super().prepare(request,pk)
 def checked_csv(self,request,clients=False):
  if not serializers.BooleanField().run_validation(request.data.get('confirm_india_base',False)):raise ValidationError('Confirm that every company in this import is based in India, not merely hiring there.')
  text=serializers.CharField(max_length=1_000_000,trim_whitespace=False).run_validation(request.data.get('csv'))
  rows=list(csv.DictReader(io.StringIO(text)))
  if not rows:raise ValidationError('The CSV has no records.')
  for i,row in enumerate(rows,2):
   if not india_based(row.get('country')):raise ValidationError(f'Row {i}: country must confirm an India-based company. Foreign and unknown bases are excluded.')
   try:domain=normalize_domain(row.get('domain'))
   except DomainValidationError:raise ValidationError(f'Row {i}: invalid company domain.')
   existing=Company.objects.filter(domain=domain).first()
   if existing and not india_based(existing.country):raise ValidationError(f'Row {i}: existing company base requires review.')
   if not clients and row.get('kind') not in WORKSPACE_KINDS:raise ValidationError(f'Row {i}: trigger is outside this workspace.')
  return text
 @action(detail=False,methods=['post'],url_path='previous-clients')
 @transaction.atomic
 def previous(self,request):
  text=self.checked_csv(request,clients=True);response=super().previous(request);self.confirm_import(request,text);return response
 @action(detail=False,methods=['post'],url_path='preview-clients')
 def preview_clients(self,request):self.checked_csv(request,clients=True);return super().preview_clients(request)
 @action(detail=False,methods=['post'],url_path='preview-csv')
 def preview_csv(self,request):
  text=self.checked_csv(request);rows,errors=parse_csv(text)
  return Response({'valid_rows':len(rows),'errors':errors})
 @action(detail=False,methods=['post'],url_path='import-csv')
 @transaction.atomic
 def import_file(self,request):
  text=self.checked_csv(request);result=import_csv(text,request.user);self.confirm_import(request,text);return Response(result)
 def confirm_import(self,request,text):
  for row in csv.DictReader(io.StringIO(text)):
   company=Company.objects.filter(domain=normalize_domain(row.get('domain'))).first()
   if company and india_based(company.country) and (request.user.is_administrator or company.owner_id==request.user.pk):audit(request.user,'confirm_india_base',company,{'source_url':row.get('source_url',''),'confirmation':'Reviewed India-base CSV import'})
 @action(detail=True,methods=['post'])
 @transaction.atomic
 def email(self,request,pk=None):
  company=self.get_object()
  recipients=recipient_scope(request.user).filter(contact__company=company).order_by('-created_at')
  recipient=recipients.first()
  if not recipient:
   result=self.prepare(request,pk).data
   recipient=recipient_scope(request.user).filter(campaign_id=result['campaign_id'],contact_id=result['contact_id']).first()
  if not recipient:raise ValidationError('No eligible prepared contact is available.')
  draft=draft_scope(request.user).filter(recipient=recipient,step=0,in_reply_to__isnull=True).first()
  return Response({'campaign':str(recipient.campaign_id),'recipient':str(recipient.pk),'draft':str(draft.pk) if draft else ''})
 @action(detail=False,methods=['get'],url_path='draft-context')
 def draft_context(self,request):
  draft_id=serializers.UUIDField().run_validation(request.query_params.get('draft'))
  draft=draft_scope(request.user).filter(pk=draft_id).first()
  if not draft or not outreach_company_allowed(draft.recipient.contact.company):raise NotFound()
  return Response({'campaign':str(draft.recipient.campaign_id),'recipient':str(draft.recipient_id),'draft':str(draft.pk)})
 @action(detail=False,methods=['post'])
 @transaction.atomic
 def send(self,request):
  class Input(serializers.Serializer):
   draft_id=serializers.UUIDField()
   account_id=serializers.UUIDField()
   expected_revision=serializers.IntegerField(min_value=1)
   confirm_send=serializers.BooleanField()
  d=Input(data=request.data);d.is_valid(raise_exception=True);v=d.validated_data
  if not v['confirm_send']:raise ValidationError('Review the current email and confirm sending.')
  config=global_settings(lock=True)
  if config.paused:raise ValidationError('Global pause is on. No approval or delivery was created.')
  draft=draft_scope(request.user).select_for_update(of=('self',)).filter(pk=v['draft_id']).first()
  if not draft:raise NotFound()
  if not outreach_company_allowed(draft.recipient.contact.company):raise ValidationError('India headquarters or a reviewed US → India expansion exception is required.')
  from .delivery import account_scope
  account=account_scope(request.user).filter(pk=v['account_id']).first()
  if not account:raise NotFound()
  if account.provider!='mock' and (not settings.EMAIL_SEND_ENABLED or not settings.REAL_EMAIL_SENDING_APPROVED):raise ValidationError('Real sending is off. No approval or delivery was created.')
  if draft.revision!=v['expected_revision']:raise ValidationError('Email changed. Review the current revision.')
  # Only the reviewed single-recipient, one-time handoff may start here.
  # Paused, completed, recurring or shared campaigns require explicit campaign management.
  from .models import Campaign,OutboundMessage
  campaign=Campaign.objects.select_for_update().get(pk=draft.recipient.campaign_id)
  activate=campaign.status=='draft'
  if campaign.status!='active' and not (activate and campaign.frequency=='once' and campaign.recipients.count()==1):
   raise ValidationError('Activate this campaign explicitly before sending; paused or shared schedules are not resumed here.')
  if activate and OutboundMessage.objects.filter(draft__recipient__campaign=campaign).exclude(draft=draft).exists():
   raise ValidationError('Existing campaign deliveries require review before activation.')
  # Preserve the same revision checks and approval snapshots inside the final explicit action.
  if draft.status=='draft':draft=submit_draft(request.user,draft.pk,draft.revision)
  if draft.status=='pending':draft=decide(request.user,draft.pk,draft.revision,'approved','User reviewed this revision and explicitly selected Send email in the workspace.')
  message,created=queue_draft(request.user,draft.pk,account.pk,draft.revision)
  if activate and message.state=='queued':
   campaign.status='active';campaign.save(update_fields=['status','updated_at'])
   from .services import audit
   audit(request.user,'campaign_active',campaign,{'from':'draft','reason':'Explicit Review & send of one recipient','draft_id':str(draft.pk),'revision':draft.revision})
  return Response({'id':str(message.pk),'state':message.state,'queued':created})
 def report_query(self,request):
  qs=message_scope(request.user).filter(state='sent',sent_at__isnull=False).exclude(provider_message_id='')
  qs=qs.filter(draft__recipient__contact__company__in=workspace_companies(Company.objects.all(),verified_only=True).values('pk'))
  data=request.query_params.get('data','real')
  if data not in ['real','mock']:raise ValidationError('Choose real or mock records.')
  qs=qs.filter(simulated=data=='mock')
  start=request.query_params.get('from');end=request.query_params.get('to')
  if start:start=serializers.DateField().run_validation(start);qs=qs.filter(sent_at__gte=datetime.combine(start,time.min,tzinfo=ZoneInfo('Asia/Kolkata')))
  if end:end=serializers.DateField().run_validation(end);qs=qs.filter(sent_at__lt=datetime.combine(end+timedelta(days=1),time.min,tzinfo=ZoneInfo('Asia/Kolkata')))
  if start and end and start>end:raise ValidationError('Start date must not be after end date.')
  if request.query_params.get('search'):qs=qs.filter(Q(draft__recipient__contact__company__name__icontains=request.query_params['search'])|Q(draft__recipient__email__icontains=request.query_params['search']))
  return qs
 def report_row(self,m):
  return {'id':str(m.pk),'company':m.draft.recipient.contact.company.name,'recipient':m.approved_content.get('recipient_email') or m.draft.recipient.email,'subject':m.approved_content.get('subject') or m.draft.subject,'sent_at':m.sent_at,'trigger':m.draft.recipient.campaign.kind,'draft':str(m.draft_id),'conversation':str(m.draft.recipient_id),'simulated':m.simulated}
 @action(detail=False,methods=['get'],url_path='sent-report')
 def report(self,request):
  qs=self.report_query(request)
  summary={'people_sent':qs.annotate(email_key=Lower('draft__recipient__email')).values('email_key').distinct().count(),'emails_sent':qs.count(),'companies_contacted':qs.values('draft__recipient__contact__company_id').distinct().count(),'replies_received':InboxReply.objects.filter(message__in=qs,event_kind='reply').count()}
  page=self.paginate_queryset(qs.order_by('-sent_at','id'));response=self.get_paginated_response([self.report_row(m) for m in page]);response.data['summary']=summary
  return response
 @action(detail=False,methods=['get'],url_path='sent-report-export')
 def export_report(self,request):
  response=HttpResponse(content_type='text/csv');response['Content-Disposition']='attachment; filename="india-sent-emails.csv"';writer=csv.writer(response);writer.writerow(['Company','Recipient','Subject','Sent at (UTC)','Trigger'])
  for m in self.report_query(request).order_by('-sent_at','id').iterator():
   row=self.report_row(m)
   def safe(value):
    value=str(value);return "'"+value if value[:1] in ['=','+','-','@','\t','\r'] else value
   writer.writerow([safe(row['company']),safe(row['recipient']),safe(row['subject']),row['sent_at'].isoformat(),row['trigger']])
  return response
 @action(detail=False,methods=['get','post'],url_path='free-discovery')
 def free_discovery(self,request):
  from .free_discovery import state,run,schedule
  if request.method=='GET':return Response(state(request.user))
  class Input(serializers.Serializer):
   action=serializers.ChoiceField(choices=['run','start_daily','stop'])
   time_ist=serializers.RegexField(r'^(?:[01]\d|2[0-3]):[0-5]\d$',required=False)
  d=Input(data=request.data);d.is_valid(raise_exception=True);choice=d.validated_data['action']
  return Response(run(request.user) if choice=='run' else schedule(request.user,choice=='start_daily',d.validated_data.get('time_ist')))
 @action(detail=False,methods=['post'],url_path='free-job-board')
 @transaction.atomic
 def free_job_board(self,request):
  import re
  from .models import Lead,LeadStatusHistory
  from .normalization import canonical_source
  class Input(serializers.Serializer):
   name=serializers.CharField(max_length=200)
   website=serializers.URLField(max_length=300)
   base_source=serializers.URLField(max_length=1000)
   board_url=serializers.URLField(max_length=1000)
   confirm_india_base=serializers.BooleanField()
  d=Input(data=request.data);d.is_valid(raise_exception=True);v=d.validated_data
  if not v['confirm_india_base']:raise ValidationError('Confirm the company itself is based in India, using the source link.')
  parsed=urlsplit(v['board_url']);parts=parsed.path.strip('/').split('/')
  if parsed.scheme!='https' or parsed.username or parsed.password or parsed.port or not parts or not re.fullmatch(r'[a-zA-Z0-9_-]+',parts[0]):raise ValidationError('Use the public employer Greenhouse or Lever board URL.')
  provider={'job-boards.greenhouse.io':'greenhouse_board','boards.greenhouse.io':'greenhouse_board','jobs.lever.co':'lever_board'}.get(parsed.hostname)
  if not provider:raise ValidationError('Supported free boards: Greenhouse and Lever. YC and Wellfound scraping is not connected.')
  try:domain=normalize_domain(v['website']);base=canonical_source(v['base_source'])
  except DomainValidationError:raise ValidationError('Use a valid official website and India-base evidence URL.')
  from django.contrib.auth import get_user_model
  get_user_model().objects.select_for_update().get(pk=request.user.pk)
  company=Company.objects.select_for_update().filter(domain=domain).first()
  if company is None:
   unnamed=Company.objects.select_for_update().filter(owner=request.user,canonical_company__isnull=True,name__iexact=v['name'],domain__isnull=True)
   if unnamed.count()>1:raise ValidationError('Multiple company identities need review before registering a board.')
   company=unnamed.first()
   if company:company.domain=domain;company.save(update_fields=['domain','updated_at'])
  if company and (company.owner_id!=request.user.pk or not india_based(company.country)):raise ValidationError('Existing company ownership or country requires review.')
  if not company:company=Company.objects.create(owner=request.user,name=v['name'],domain=domain,country='India')
  setattr(company,provider,parts[0]);company.save(update_fields=[provider,'updated_at'])
  lead,created=Lead.objects.get_or_create(company=company,defaults={'owner':request.user})
  if created:LeadStatusHistory.objects.create(lead=lead,actor=request.user,to_status=lead.status,reason='Free job board registration')
  audit(request.user,'confirm_india_base',company,{'source_url':base,'method':'Explicit company-base confirmation with public source'})
  audit(request.user,'free_job_board',company,{'board_url':v['board_url']})
  return Response({'saved':True,'id':str(company.pk),'message':'Board saved for the next free check. No provider request was made.'})
 @action(detail=True,methods=['post'],url_path='company-website')
 @transaction.atomic
 def company_website(self,request,pk=None):
  company=self.get_object()
  if company.domain:raise ValidationError('A website is already recorded; request an identity review to change it.')
  raw=serializers.URLField(max_length=300).run_validation(request.data.get('website'))
  try:domain=normalize_domain(raw)
  except DomainValidationError:raise ValidationError('Enter the official company website.')
  if Company.objects.filter(domain=domain).exclude(pk=company.pk).exists():raise ValidationError('That domain already belongs to another company; review the records before combining them.')
  company.domain=domain;company.save(update_fields=['domain','updated_at']);audit(request.user,'confirm_company_website',company,{'website':raw});return Response({'saved':True})
 @action(detail=False,methods=['get'])
 def sources(self,request):
  return Response({'country':'India','automatic_discovery_enabled':True,'funding':['Entrackr RSS'],'hiring':['Greenhouse public job API','Lever public job API'],'not_connected':['YC Jobs','Wellfound','Tracxn','Crunchbase'],'mode':'Free Entrackr RSS and employer job APIs connected. YC and Wellfound automation are not connected; paid providers remain off.','unresolved_source':'The earlier source name “lindership” still needs a URL.'})
