"""Generate the small MVP contract from actual DRF serializers; no plugin needed."""
import os, sys, json
from pathlib import Path
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'backend'));os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings')
import django;django.setup()
from rest_framework import serializers as s
from crm.serializers import CompanySerializer, ContactSerializer, EvidenceSerializer, SignalSerializer, LeadSerializer, TransitionSerializer, AssignmentSerializer, QuickLeadSerializer, HistorySerializer, AuditSerializer
from accounts.views import LoginInput
from crm.opportunity_views import OpportunityInput, OpportunitySerializer
from crm.discovery import DiscoveryInput
from crm.discovery_views import DiscoveryOutput, ScheduleSerializer, CSVInput
from crm.campaigns import CampaignSerializer, RecipientSerializer, RecipientInput
from crm.email_views import TemplateSerializer, DraftSerializer, DraftDetailSerializer, ApprovalSerializer, ContextInput, ManualDraftInput, GenerateInput, PreviewInput, RevisionInput, EditInput, DecisionInput, BulkItem, BulkDecisions
from crm.delivery_views import (AccountSerializer,MockAccountInput,DeliverySettingsInput,QueueItem,QueueInput,MessageSerializer,ReplySerializer,ReplyInput,CorrectionInput,ConversationSerializer,ConversationInput,SuppressionSerializer,SuppressionInput,NotificationSerializer,DNSInput)
spec={'openapi':'3.0.3','info':{'title':'ENTER Outreach local MVP','version':'0.1.0'},'servers':[{'url':'http://127.0.0.1:8001'}], 'security':[{'session':[]}], 'paths':{},'components':{'securitySchemes':{'session':{'type':'apiKey','in':'cookie','name':'sessionid'}},'schemas':{}}}
def schema(serializer):
    props={};required=[]
    for name,f in serializer().fields.items():
        obj={'type':'string'}
        if isinstance(f,s.JSONField):obj={'type':'object'}
        elif isinstance(f,s.ListField):obj={'type':'array','items':{'type':'integer' if isinstance(f.child,s.IntegerField) else 'string'}}
        elif isinstance(f,s.ListSerializer):obj={'type':'array','items':{'$ref':'#/components/schemas/'+type(f.child).__name__}}
        elif isinstance(f,s.BaseSerializer):obj={'$ref':'#/components/schemas/'+type(f).__name__}
        elif isinstance(f,s.IntegerField):obj={'type':'integer'}
        elif isinstance(f,s.BooleanField):obj={'type':'boolean'}
        elif isinstance(f,s.DateTimeField):obj={'type':'string','format':'date-time'}
        elif isinstance(f,s.EmailField):obj={'type':'string','format':'email'}
        elif isinstance(f,s.UUIDField):obj={'type':'string','format':'uuid'}
        if f.read_only:obj['readOnly']=True
        if f.write_only:obj['writeOnly']=True
        if f.allow_null:obj['nullable']=True
        if isinstance(f,s.ChoiceField):obj['enum']=list(f.choices)
        if f.required:required.append(name)
        props[name]=obj
    return {'type':'object','properties':props,'required':required}
for cls in [OpportunityInput,OpportunitySerializer,CompanySerializer,ContactSerializer,EvidenceSerializer,SignalSerializer,LeadSerializer,TransitionSerializer,AssignmentSerializer,QuickLeadSerializer,HistorySerializer,AuditSerializer,LoginInput,DiscoveryInput,DiscoveryOutput,ScheduleSerializer,CSVInput,CampaignSerializer,RecipientSerializer,RecipientInput,TemplateSerializer,DraftSerializer,DraftDetailSerializer,ApprovalSerializer,ContextInput,ManualDraftInput,GenerateInput,PreviewInput,RevisionInput,EditInput,DecisionInput,BulkItem,BulkDecisions,AccountSerializer,MockAccountInput,DeliverySettingsInput,QueueItem,QueueInput,MessageSerializer,ReplySerializer,ReplyInput,CorrectionInput,ConversationSerializer,ConversationInput,SuppressionSerializer,SuppressionInput,NotificationSerializer,DNSInput]:
    spec['components']['schemas'][cls.__name__]=schema(cls)
def ref(name):return {'$ref':'#/components/schemas/'+name}
def operation(path,method,summary,output=None,body=None,paginated=False,public=False):
    response=ref(output) if output else {'type':'object'}
    if paginated:response={'type':'object','properties':{'count':{'type':'integer'},'next':{'type':'string','nullable':True},'previous':{'type':'string','nullable':True},'results':{'type':'array','items':response}}}
    op={'summary':summary,'responses':{'201' if method=='post' and ('create' in summary.lower()) else '200':{'description':'Success','content':{'application/json':{'schema':response}}},'400':{'description':'Validation error'},'403':{'description':'Authentication, role or CSRF denied'},'404':{'description':'Not found or outside ownership scope'},'409':{'description':'Constraint conflict'},'429':{'description':'Rate limit'}}}
    params=[]
    if '{id}' in path:params.append({'name':'id','in':'path','required':True,'schema':{'type':'string','format':'uuid'}})
    if method in ['post','put','patch']:params.append({'name':'X-CSRFToken','in':'header','required':True,'schema':{'type':'string'}})
    if paginated:
        params += [{'name':key,'in':'query','schema':{'type':'integer' if key in ['page','page_size'] else 'string'}} for key in ['page','page_size','search','ordering']]
    if params:op['parameters']=params
    if body:op['requestBody']={'required':True,'content':{'application/json':{'schema':ref(body)}}}
    if public:op['security']=[]
    spec['paths'].setdefault('/api/v1/'+path,{})[method]=op
for route,cls in [('companies',CompanySerializer),('contacts',ContactSerializer),('evidence',EvidenceSerializer),('signals',SignalSerializer),('leads',LeadSerializer)]:
    name=cls.__name__
    operation(route+'/','get','List scoped '+route,name,paginated=True)
    operation(route+'/','post','Create '+route,name,name)
    for method in ['get','put','patch']:operation(route+'/{id}/',method,'Retrieve or update scoped '+route,name,name if method!='get' else None)
for action,cls in [('assign',AssignmentSerializer),('transition',TransitionSerializer)]:operation('leads/{id}/'+action+'/','post',action+' lead','LeadSerializer',cls.__name__)
operation('leads/{id}/rescore/','post','Recalculate verified-evidence score','LeadSerializer')
operation('leads/{id}/history/','get','Lead status history','HistorySerializer',paginated=True)
operation('leads/quick-create/','post','Create company, contact and lead atomically','LeadSerializer','QuickLeadSerializer')
operation('audit-events/','get','Administrator audit history','AuditSerializer',paginated=True)
operation('audit-events/{id}/','get','Administrator audit detail','AuditSerializer')
for path,method,body,public in [('auth/csrf/','get',None,True),('auth/login/','post','LoginInput',True),('auth/logout/','post',None,False),('auth/me/','get',None,False),('dashboard/','get',None,False),('health/live/','get',None,True),('health/ready/','get',None,True)]:operation(path,method,path,None,body,public=public)
spec['paths']['/api/v1/auth/logout/']['post']['responses']['204']={'description':'Logged out'}
spec['paths']['/api/v1/health/ready/']['get']['responses']['503']={'description':'Database unavailable or migrations missing'}
operation('opportunities/','get','Company-level opportunities; real records by default','OpportunitySerializer',paginated=True)
operation('opportunities/','post','Add opportunity; detect date automatically, reuse domain',body='OpportunityInput')
operation('opportunities/{id}/','get','Shared company details, signals, contacts and readiness','OpportunitySerializer')
operation('opportunities/filter-options/','get','Ownership-scoped location and evidence source choices for Opportunities filters')
operation('opportunities/metrics/','get','Scoped companies, needs-review, needs-contact and ready-for-outreach counts')
operation('opportunities/providers/','get','Actual provider operation statuses and credit reservations')
for route in ['qualify','review-evidence','contacts','primary-contact','find-contacts','verify-contact','prepare-outreach']:
    operation('opportunities/{id}/'+route+'/','post',route+'; ownership enforced, paid providers require explicit credit confirmation')
operation('opportunities/{id}/overview/','patch','Update company details and known board tokens')
for route in ['history','communications']:
    operation('opportunities/{id}/'+route+'/','get','Scoped company '+route,paginated=True)
operation('opportunities/broader-discovery/','post','One confirmed TheirStack request, maximum 5 jobs; no retry')
operation('opportunities/preview-clients/','post','Validate previous-client CSV without saving; count existing rows and errors',body='CSVInput')
operation('opportunities/clients-template/','get','Download previous-client CSV header template')
operation('opportunities/previous-clients/','post','Import previous clients CSV and match current hiring evidence',body='CSVInput')
operation('discovery/','get','Scoped discovery records','DiscoveryOutput',paginated=True)
operation('discovery/','post','Create or deduplicate a discovery record',body='DiscoveryInput')
operation('discovery/{id}/','get','Scoped discovery evidence','DiscoveryOutput')
operation('discovery/run/','post','Run configured free public discovery sources')
operation('discovery/preview-csv/','post','Validate CSV without saving',body='CSVInput')
operation('discovery/import-csv/','post','Import validated CSV atomically',body='CSVInput')
operation('discovery/sample-csv/','get','Download fictional CSV template')
operation('discovery-schedule/','get','Read own discovery schedule','ScheduleSerializer')
operation('discovery-schedule/','patch','Configure own discovery schedule','ScheduleSerializer','ScheduleSerializer')
operation('campaigns/','get','List scoped campaigns','CampaignSerializer',paginated=True)
operation('campaigns/','post','Create draft campaign','CampaignSerializer','CampaignSerializer')
for method in ['get','put','patch']:
    operation('campaigns/{id}/',method,'Read or update campaign','CampaignSerializer','CampaignSerializer' if method!='get' else None)
for action in ['pause','resume']:
    operation('campaigns/{id}/'+action+'/','post',action+' campaign; sending remains disabled','CampaignSerializer')
operation('campaigns/{id}/eligible-contacts/','get','Matching scoped decision-makers','ContactSerializer',paginated=True)
operation('campaigns/{id}/recipients/','get','Selected recipients','RecipientSerializer',paginated=True)
operation('campaigns/{id}/recipients/','post','Select recipients once, skipping duplicate contact/email',body='RecipientInput')
operation('email-templates/','get','List owned reusable templates','TemplateSerializer',paginated=True)
operation('email-templates/','post','Create reusable email/newsletter template','TemplateSerializer','TemplateSerializer')
for method in ['get','put','patch']:
    operation('email-templates/{id}/',method,'Read or edit template','TemplateSerializer','TemplateSerializer' if method!='get' else None)
operation('email-templates/preview/','post','Preview sanitized template layout without saving',body='TemplateSerializer')
operation('email-templates/variables/','get','Merge variables, AI mode and aggregate usage limits')
operation('email-drafts/','get','List scoped drafts, filter status/campaign','DraftSerializer',paginated=True)
operation('email-drafts/{id}/','get','Draft, evidence, isolated preview and approval history','DraftDetailSerializer')
operation('email-drafts/{id}/','patch','Edit with optimistic revision check; invalidate approval','DraftDetailSerializer','EditInput')
operation('email-drafts/manual/','post','Save user-written draft without AI or approval; existing email is preserved.',body='ManualDraftInput')
operation('email-drafts/generate/','post','Mock/templates: up to 50 drafts. Live Gemini: one explicitly confirmed recipient, quota checked, no retry.',body='GenerateInput')
operation('email-drafts/preview/','post','Individual recipient preview without saving',body='PreviewInput')
operation('email-drafts/{id}/regenerate/','post','Intentionally regenerate new pending revision','DraftDetailSerializer','RevisionInput')
operation('email-drafts/{id}/decision/','post','Approve or reject exact revision','DraftDetailSerializer','DecisionInput')
operation('email-drafts/bulk-decision/','post','Review up to 25 drafts with per-item validation',body='BulkDecisions')
operation('email-drafts/recipients/','get','Scoped campaign recipients for individual previews',paginated=True)
spec['components']['schemas']['DiscoveryDraftInput']={'type':'object','required':['signal_id','campaign_id'],'properties':{'signal_id':{'type':'string','format':'uuid'},'campaign_id':{'type':'string','format':'uuid'}}}
operation('email-drafts/from-discovery/','post','Select discovery contact, enroll and generate once',body='DiscoveryDraftInput')
operation('delivery-settings/','get','Global pause, limits and live-use gates')
operation('delivery-settings/','patch','BD may pause; administrator resumes/changes limits',body='DeliverySettingsInput')
operation('email-accounts/','get','Scoped sender accounts; no token values','AccountSerializer',paginated=True)
for method in ['get','patch','put']:
    operation('email-accounts/{id}/',method,'Read/update account configuration','AccountSerializer','AccountSerializer' if method!='get' else None)
operation('email-accounts/connect-mock/','post','Connect fictional simulated mailbox','AccountSerializer','MockAccountInput')
for action in ['sync','disconnect']:
    operation('email-accounts/{id}/'+action+'/','post',action+' authorized account')
operation('email-accounts/oauth/start/','post','Start gated OAuth with session state and PKCE')
operation('email-accounts/oauth/callback/','get','Validate state, exchange code and redirect to Settings')
for route,output in [('messages','MessageSerializer'),('replies','ReplySerializer'),('conversations','ConversationSerializer')]:
    operation(route+'/','get','List scoped '+route,output,paginated=True)
    operation(route+'/{id}/','get','Scoped '+route+' detail',output)
operation('messages/queue/','post','Queue up to 25 approved revisions, per-item validation',body='QueueInput')
operation('messages/process-mock/','post','Process only owned due mock jobs; honor pause')
for action in ['cancel','reconcile','process-mock']:
    operation('messages/{id}/'+action+'/','post',action+' delivery; never blind resend','MessageSerializer')
operation('replies/simulate/','post','Inject a fictional reply or bounce','ReplySerializer','ReplyInput')
operation('replies/{id}/correct/','post','Correct classification with history','ReplySerializer','CorrectionInput')
operation('conversations/{id}/status/','post','Record local meeting/conversion state','ConversationSerializer','ConversationInput')
operation('suppressions/','get','Central suppressions within contact scope','SuppressionSerializer',paginated=True)
operation('suppressions/','post','Suppress address and cancel pending outreach','SuppressionSerializer','SuppressionInput')
operation('notifications/','get','Assigned BD notifications','NotificationSerializer',paginated=True)
operation('notifications/{id}/read/','post','Acknowledge own notification','NotificationSerializer')
operation('contacts/{id}/verify-email/','post','Mock verification; no real mailbox checks')
operation('deliverability/check/','post','Offline supplied SPF/DKIM/DMARC TXT checks',body='DNSInput')
for method in ['get','post']:
    operation('unsubscribe/{token}/',method,'Signed unsubscribe confirmation/action',public=True)
    spec['paths']['/api/v1/unsubscribe/{token}/'][method]['parameters']=[{'name':'token','in':'path','required':True,'schema':{'type':'string'}}]
spec['components']['schemas']['SubmitDraftInput']={'type':'object','required':['expected_revision'],'properties':{'expected_revision':{'type':'integer','minimum':1}}}
spec['components']['schemas']['ReplyDraftInput']={'type':'object','required':['reply_id','body_html'],'properties':{'reply_id':{'type':'string','format':'uuid'},'body_html':{'type':'string','maxLength':50000},'expected_revision':{'type':'integer','minimum':1}}}
operation('email-drafts/{id}/submit/','post','Submit current draft revision for review','DraftDetailSerializer','SubmitDraftInput')
operation('conversations/unread-count/','get','Count scoped conversations unread by the current user')
for state in ['read','unread']:
    operation('conversations/{id}/'+state+'/','post','Mark this conversation '+state+' for the current user','ConversationSerializer')
operation('conversations/{id}/reply-draft/','post','Save a manual reply draft; explicit submission and approval required','DraftDetailSerializer','ReplyDraftInput')
spec['components']['schemas']['ConfirmedDiscoveryInput']={'type':'object','properties':{'confirm_credits':{'type':'boolean','default':False}}}
spec['components']['schemas']['PredictLeadsDiscoveryInput']={'type':'object','required':['signal'],'properties':{'signal':{'type':'string','enum':['funding','hiring','leadership','expansion']},'confirm_credits':{'type':'boolean','default':False}}}
operation('workspace/broader-discovery/','post','India hiring discovery; HQ separate from job location; up to five credits only after confirmation; cached reuse is free',body='ConfirmedDiscoveryInput')
operation('workspace/predictleads-discovery/','post','Official PredictLeads v3; up to five records; explicit credits, no pagination, no retry; unknown HQ requires administrator review',body='PredictLeadsDiscoveryInput')
spec['components']['schemas']['WorkspaceEvidenceReviewInput']={'type':'object','required':['evidence_id','status','note'],'properties':{'evidence_id':{'type':'string','format':'uuid'},'status':{'type':'string','enum':['verified','rejected','unverified']},'note':{'type':'string','maxLength':1000},'hq_country':{'type':'string','enum':['India','United States']},'hq_source_url':{'type':'string','format':'uri'},'confirm_headquarters':{'type':'boolean'},'confirm_us_india_expansion':{'type':'boolean'}}}
operation('workspace/{id}/review-evidence/','post','Administrator review; HQ evidence required for unknown bases; explicit US headquarters and India expansion confirmation required for US exception',body='WorkspaceEvidenceReviewInput')
(root/'docs/openapi.json').write_text(json.dumps(spec,indent=2)+'\n')
print('OpenAPI contract generated.')
