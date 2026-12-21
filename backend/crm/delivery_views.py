"""Local Settings, queue and Inbox APIs. All real integrations remain server-gated."""
import uuid
from django.conf import settings
from django.core import signing
from django.db import transaction
from django.db.models import Q, Count, Exists, OuterRef
from django.http import HttpResponse, HttpResponseRedirect
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from rest_framework import serializers,viewsets,mixins
from rest_framework.decorators import action,api_view,permission_classes,authentication_classes
from rest_framework.permissions import AllowAny
from rest_framework.exceptions import ValidationError,PermissionDenied,NotFound
from rest_framework.response import Response
from .models import (EmailAccount,OutboundMessage,InboxReply,Suppression,Notification,CampaignRecipient,Contact,Company)
from .permissions import ActiveOutreachUser
from .selectors import visible
from .services import audit
from .delivery import (global_settings,account_scope,message_scope,queue_draft,scheduler_tick,cancel_message,
    reconcile_message,suppress,ingest_reply,correct_classification,unsubscribe_token,cancel_email_pending,sync_account)
from .mail_providers import encrypt_tokens,begin_oauth,complete_oauth,gmail_provider,MockEmailVerifier
from .deliverability import check_records

class AccountSerializer(serializers.ModelSerializer):
    simulated=serializers.SerializerMethodField()
    class Meta:
        model=EmailAccount
        fields=['id','email','display_name','provider','connected','daily_limit','owner','last_sync_at','sync_error','simulated']
        read_only_fields=['id','email','provider','connected','owner','last_sync_at','sync_error']
    def get_simulated(self,obj):return obj.provider=='mock'
    def validate_display_name(self,value):
        if '\n' in value or '\r' in value:raise ValidationError('Sender display name must be one line.')
        return value
    def validate_daily_limit(self,value):
        if value<1 or value>1000:raise ValidationError('Use a daily limit from 1 to 1000.')
        return value
class MockAccountInput(serializers.Serializer):
    def validate_display_name(self,value):
        if '\n' in value or '\r' in value:raise ValidationError('Sender display name must be one line.')
        return value
    email=serializers.EmailField()
    display_name=serializers.CharField(max_length=150)
    daily_limit=serializers.IntegerField(min_value=1,max_value=1000,default=20)
    def validate_email(self,value):
        value=value.strip().lower()
        if not value.endswith('.example'):raise ValidationError('Mock accounts must use fictional .example addresses.')
        return value

class AccountViewSet(mixins.ListModelMixin,mixins.RetrieveModelMixin,mixins.UpdateModelMixin,viewsets.GenericViewSet):
    serializer_class=AccountSerializer
    permission_classes=[ActiveOutreachUser]
    ordering=['created_at','id']
    def get_queryset(self):return account_scope(self.request.user)
    @transaction.atomic
    def perform_update(self,serializer):
        global_settings(lock=True)
        serializer.instance=EmailAccount.objects.select_for_update().get(pk=serializer.instance.pk)
        account=serializer.save();audit(self.request.user,'email_account_update',account)
    @action(detail=False,methods=['post'],url_path='connect-mock')
    @transaction.atomic
    def connect_mock(self,request):
        global_settings(lock=True)
        data=MockAccountInput(data=request.data);data.is_valid(raise_exception=True)
        values=data.validated_data
        account=EmailAccount.objects.filter(email__iexact=values['email']).first()
        if account and account.owner_id!=request.user.pk:raise ValidationError('Mailbox unavailable; ask an administrator.')
        account,_=EmailAccount.objects.update_or_create(email=values['email'],defaults={**values,'owner':request.user,'provider':'mock','connected':True,
            'encrypted_tokens':encrypt_tokens({'provider':'mock','refresh_token':'fictional-mock-refresh-token'})})
        audit(request.user,'mock_account_connect',account)
        return Response(self.get_serializer(account).data)
    @action(detail=True,methods=['post'])
    @transaction.atomic
    def disconnect(self,request,pk=None):
        global_settings(lock=True);account=self.get_object()
        account.connected=False;account.encrypted_tokens='';account.save(update_fields=['connected','encrypted_tokens','updated_at'])
        pending=OutboundMessage.objects.filter(account=account,state__in=['queued','retry','awaiting_approval'])
        from .models import EmailDraft
        EmailDraft.objects.filter(pk__in=pending.filter(draft__step__gt=0).values('draft_id')).update(status='cancelled',updated_at=timezone.now())
        pending.update(state='cancelled',last_error='Sender account disconnected.',updated_at=timezone.now())
        audit(request.user,'email_account_disconnect',account)
        return Response(self.get_serializer(account).data)
    @action(detail=True,methods=['post'])
    def sync(self,request,pk=None):
        account=self.get_object()
        if not account.connected:raise ValidationError('Account is disconnected.')
        received=sync_account(account)
        return Response({'received':received,'simulated':account.provider=='mock'})
    @action(detail=False,methods=['post'],url_path='oauth/start')
    def oauth_start(self,request):return Response({'authorization_url':begin_oauth(request)})
    @action(detail=False,methods=['get'],url_path='oauth/callback')
    def oauth_callback(self,request):
        account=complete_oauth(request);audit(request.user,'gmail_connect',account)
        return HttpResponseRedirect(settings.OUTREACH_FRONTEND_BASE_URL.rstrip('/')+'/?gmail=connected')

class DeliverySettingsInput(serializers.Serializer):
    paused=serializers.BooleanField(required=False)
    daily_limit=serializers.IntegerField(required=False,min_value=1,max_value=1000)
    cooldown_days=serializers.IntegerField(required=False,min_value=1,max_value=30)

@api_view(['GET','PATCH'])
def delivery_settings(request):
    with transaction.atomic():
        config=global_settings(lock=request.method=='PATCH')
        if request.method=='PATCH':
            data=DeliverySettingsInput(data=request.data);data.is_valid(raise_exception=True)
            values=data.validated_data
            if not request.user.is_administrator and (any(key!='paused' for key in values) or values.get('paused') is not True):
                raise PermissionDenied('BD users may pause globally; an administrator must resume or change global limits.')
            for key,value in values.items():setattr(config,key,value)
            config.save()
            # DeliverySettings is not a Record; audit() supports its model/id normally.
            audit(request.user,'delivery_settings',config,values)
        from .settings_status import integration_status
        return Response({'integrations':integration_status(request.user),'free_discovery_extended':bool(getattr(settings,'FREE_BROAD_DISCOVERY_ENABLED',False)),'developer_tools_enabled':bool(settings.DEBUG and getattr(settings,'AI_SIMULATION_ALLOWED',True)),'offline_review':bool(settings.DEBUG and getattr(settings,'LOCAL_REVIEW_OFFLINE',False)),'paused':config.paused,'daily_limit':config.daily_limit,'cooldown_days':config.cooldown_days,
            'day_time_zone':settings.OUTREACH_DAY_TIME_ZONE,'real_sending_enabled':bool(settings.REAL_EMAIL_SENDING_APPROVED and settings.EMAIL_SEND_ENABLED),'live_connection_enabled':settings.GMAIL_LIVE_CONNECTION_APPROVED,
            'intended_sender':settings.OUTREACH_SENDER_EMAIL,'ai_provider':settings.AI_PROVIDER,'reply_ai_provider':settings.REPLY_AI_PROVIDER,'is_administrator':request.user.is_administrator})

class QueueItem(serializers.Serializer):
    id=serializers.UUIDField()
    expected_revision=serializers.IntegerField(min_value=1)
class QueueInput(serializers.Serializer):
    account_id=serializers.UUIDField()
    items=QueueItem(many=True,allow_empty=False,max_length=25)
    mock_outcome=serializers.ChoiceField(choices=['success','transient_once','ambiguous','permanent_failure'],default='success')

class MessageSerializer(serializers.ModelSerializer):
    company_name=serializers.CharField(source='draft.recipient.contact.company.name',read_only=True)
    recipient_email=serializers.CharField(source='draft.recipient.email',read_only=True)
    recipient_id=serializers.UUIDField(source='draft.recipient_id',read_only=True)
    subject=serializers.SerializerMethodField()
    step=serializers.IntegerField(source='draft.step',read_only=True)
    sender_email=serializers.CharField(source='account.email',read_only=True)
    class Meta:
        model=OutboundMessage
        fields=['id','draft','account','recipient_id','company_name','recipient_email','sender_email','subject','step','state','due_at','approved_revision','sent_at','attempts','last_error','simulated','provider_message_id','provider_thread_id','rfc_message_id','attempt_log']
    def get_subject(self,obj):return obj.approved_content.get('subject',obj.draft.subject)

class MessageViewSet(mixins.ListModelMixin,mixins.RetrieveModelMixin,viewsets.GenericViewSet):
    serializer_class=MessageSerializer
    permission_classes=[ActiveOutreachUser]
    search_fields=['draft__recipient__contact__company__name','draft__recipient__email']
    ordering=['-created_at','id']
    def get_queryset(self):
        qs=message_scope(self.request.user)
        if self.request.query_params.get('state'):qs=qs.filter(state=self.request.query_params['state'])
        if self.request.query_params.get('followups')=='true':qs=qs.filter(draft__step__gt=0)
        if self.request.query_params.get('upcoming')=='true':qs=qs.filter(state__in=['awaiting_approval','queued','retry'])
        return qs
    @action(detail=False,methods=['post'])
    def queue(self,request):
        data=QueueInput(data=request.data);data.is_valid(raise_exception=True);values=data.validated_data
        results=[]
        from rest_framework.exceptions import APIException
        for item in values['items']:
            try:
                message,created=queue_draft(request.user,item['id'],values['account_id'],item['expected_revision'],values['mock_outcome'])
                results.append({'id':str(message.pk),'draft':str(item['id']),'state':message.state,'queued':created})
            except APIException as exc:results.append({'draft':str(item['id']),'error':exc.detail})
        return Response({'results':results,'real_sending_enabled':bool(settings.REAL_EMAIL_SENDING_APPROVED and settings.EMAIL_SEND_ENABLED)})
    @action(detail=False,methods=['post'],url_path='process-mock')
    def process_mock(self,request):
        return Response({'processed':scheduler_tick(actor=request.user),'simulated':True,'paused':global_settings().paused})
    @action(detail=True,methods=['post'],url_path='process-mock')
    def process_one_mock(self,request,pk=None):
        message=message_scope(request.user).filter(pk=pk).first()
        if not message:raise NotFound()
        if not message.simulated:raise ValidationError('This action only processes simulated messages.')
        from .delivery import process_message
        process_message(message.pk);message.refresh_from_db()
        return Response(self.get_serializer(message).data)
    @action(detail=True,methods=['post'])
    def cancel(self,request,pk=None):
        return Response(self.get_serializer(cancel_message(request.user,pk)).data)
    @action(detail=True,methods=['post'])
    def reconcile(self,request,pk=None):
        return Response(self.get_serializer(reconcile_message(request.user,pk)).data)

class ReplySerializer(serializers.ModelSerializer):
    class Meta:
        model=InboxReply
        fields=['id','message','sender','body','received_at','event_kind','category','classification_source','classification_reason','classification_history','classification_details','simulated','provider_message_id','provider_thread_id']
class ReplyInput(serializers.Serializer):
    message_id=serializers.UUIDField()
    body=serializers.CharField(max_length=10000)
    event_kind=serializers.ChoiceField(choices=['reply','permanent_bounce','temporary_bounce'],default='reply')
    provider_message_id=serializers.CharField(max_length=150,required=False)
class CorrectionInput(serializers.Serializer):
    category=serializers.ChoiceField(choices=InboxReply.Category.choices)
    reason=serializers.CharField(max_length=300)
class ReplyViewSet(mixins.ListModelMixin,mixins.RetrieveModelMixin,viewsets.GenericViewSet):
    serializer_class=ReplySerializer
    permission_classes=[ActiveOutreachUser]
    ordering=['-received_at','-id']
    def get_queryset(self):return InboxReply.objects.filter(message_id__in=message_scope(self.request.user).values('pk'))
    @action(detail=False,methods=['post'],url_path='simulate')
    def simulate(self,request):
        data=ReplyInput(data=request.data);data.is_valid(raise_exception=True);values=data.validated_data
        message=message_scope(request.user).filter(pk=values['message_id']).first()
        if not message:raise NotFound()
        if not message.simulated:raise ValidationError('Only mock conversations accept simulated events.')
        values['provider_message_id']=values.get('provider_message_id') or 'mock-incoming-'+str(uuid.uuid4())
        reply,created=ingest_reply(**values)
        return Response({**self.get_serializer(reply).data,'created':created})
    @action(detail=True,methods=['post'])
    def classify(self,request,pk=None):
        reply=self.get_object()
        if request.data.get('confirm_ai_usage') is not True:raise ValidationError('Confirm one paid AI request before classification.')
        from .reply_ai import classify_reply
        return Response(self.get_serializer(classify_reply(request.user,reply.pk,confirmed=True)).data)

    @action(detail=True,methods=['post'])
    def correct(self,request,pk=None):
        self.get_object();data=CorrectionInput(data=request.data);data.is_valid(raise_exception=True)
        return Response(self.get_serializer(correct_classification(request.user,pk,**data.validated_data)).data)

class ConversationSerializer(serializers.ModelSerializer):
    unread=serializers.BooleanField(read_only=True)

    latest_subject=serializers.SerializerMethodField()
    latest_preview=serializers.SerializerMethodField()
    latest_at=serializers.SerializerMethodField()
    def latest_message(self,obj):
        return message_scope(self.context['request'].user).filter(draft__recipient=obj,state='sent').order_by('-sent_at').first()
    def get_latest_subject(self,obj):
        message=self.latest_message(obj)
        return message.approved_content.get('subject','') if message else ''
    def get_latest_preview(self,obj):
        message=self.latest_message(obj)
        if not message:return ''
        reply=InboxReply.objects.filter(message__draft__recipient=obj).order_by('-received_at').first()
        return (reply.body.split('\nOn ')[0].split('\n>')[0] if reply and reply.received_at>=message.sent_at else plain_message(message))[:120]
    def get_latest_at(self,obj):
        message=self.latest_message(obj)
        if not message:return None
        reply=InboxReply.objects.filter(message__draft__recipient=obj).order_by('-received_at').first()
        return max(reply.received_at,message.sent_at) if reply else message.sent_at

    company_name=serializers.CharField(source='contact.company.name',read_only=True)
    company_domain=serializers.CharField(source='contact.company.domain',read_only=True)
    contact_name=serializers.CharField(source='contact.name',read_only=True)
    designation=serializers.CharField(source='contact.title',read_only=True)
    verification_status=serializers.CharField(source='contact.email_verification_status',read_only=True)
    campaign_name=serializers.CharField(source='campaign.name',read_only=True)
    class Meta:
        model=CampaignRecipient
        fields=['unread','latest_subject','latest_preview','latest_at','id','contact','company_name','company_domain','contact_name','designation','email','verification_status','campaign_name','reply_status','meeting_status','meeting_at','conversion_status','converted_at','conversation_note']
class ConversationInput(serializers.Serializer):
    meeting_status=serializers.ChoiceField(choices=['none','requested','scheduled','completed','cancelled'],required=False)
    meeting_at=serializers.DateTimeField(required=False,allow_null=True)
    conversion_status=serializers.ChoiceField(choices=['none','converted','lost'],required=False)
    conversation_note=serializers.CharField(max_length=1000,allow_blank=True,required=False)
class ConversationViewSet(mixins.ListModelMixin,mixins.RetrieveModelMixin,viewsets.GenericViewSet):
    serializer_class=ConversationSerializer
    permission_classes=[ActiveOutreachUser]
    search_fields=['contact__company__name','contact__name','email']
    ordering=['-updated_at','id']
    def get_queryset(self):
        from django.db.models import OuterRef,Subquery,Exists,Q,Value,DateTimeField,BooleanField
        from django.db.models.functions import Coalesce
        from datetime import datetime,timezone as dt_timezone
        from .models import ConversationRead
        qs=CampaignRecipient.objects.select_related('contact__company','campaign').filter(email_drafts__delivery__isnull=False).distinct()
        if not self.request.user.is_administrator:qs=qs.filter(campaign__owner=self.request.user,contact__company__owner=self.request.user)
        if self.request.query_params.get('real')=='true':
            qs=qs.filter(email_drafts__delivery__simulated=False,email_drafts__delivery__state='sent').distinct()
        if self.request.query_params.get('india_only')=='true':
            from .workspace_views import workspace_companies
            from .models import Company
            qs=qs.filter(contact__company__in=workspace_companies(Company.objects.all(),verified_only=True).values('pk'))
        read=ConversationRead.objects.filter(actor=self.request.user,recipient_id=OuterRef('pk'))
        qs=qs.annotate(read_at=Coalesce(Subquery(read.values('read_at')[:1]),Value(datetime(1970,1,1,tzinfo=dt_timezone.utc)),output_field=DateTimeField()),manual_unread=Coalesce(Subquery(read.values('marked_unread')[:1]),Value(False),output_field=BooleanField()))
        incoming=InboxReply.objects.filter(message__draft__recipient_id=OuterRef('pk'),received_at__gt=OuterRef('read_at'))
        if self.request.query_params.get('real')=='true':incoming=incoming.filter(simulated=False)
        qs=qs.annotate(unread=Exists(incoming)|Q(manual_unread=True))
        if self.request.query_params.get('unread')=='true':qs=qs.filter(unread=True)
        if self.request.query_params.get('classification'):qs=qs.filter(reply_status=self.request.query_params['classification'])
        if self.request.query_params.get('interested')=='true':qs=qs.filter(reply_status__in=['interested','meeting_requested','hiring_requirement_shared'])
        return qs
    def retrieve(self,request,*args,**kwargs):
        recipient=self.get_object()
        messages=message_scope(request.user).filter(draft__recipient=recipient).order_by('created_at')
        if request.query_params.get('real')=='true':messages=messages.filter(simulated=False)
        replies=InboxReply.objects.filter(message_id__in=messages.values('pk')).order_by('received_at')
        if request.query_params.get('real')=='true':replies=replies.filter(simulated=False)
        return Response({**self.get_serializer(recipient).data,'messages':[{**MessageSerializer(m).data,'body_html':m.rendered_html if m.approved_content else '', 'body_text':plain_message(m)} for m in messages],
            'answered_reply_ids':list(recipient.email_drafts.filter(in_reply_to__isnull=False,delivery__state='sent').values_list('in_reply_to_id',flat=True)),'reply_drafts':list(recipient.email_drafts.filter(in_reply_to__isnull=False).exclude(delivery__state='sent').values('id','in_reply_to_id','subject','body_html','status','revision')),'replies':ReplySerializer(replies,many=True).data,'suppressed':Suppression.objects.filter(email__iexact=recipient.email).exists()})
    @action(detail=False,methods=['get'],url_path='unread-count')
    def unread_count(self,request):
        return Response({'count':self.get_queryset().filter(unread=True).count()})
    @action(detail=True,methods=['post'])
    def read(self,request,pk=None):
        return self.set_read_state(request,False)
    @action(detail=True,methods=['post'])
    def unread(self,request,pk=None):
        return self.set_read_state(request,True)
    def set_read_state(self,request,marked_unread):
        from .models import ConversationRead
        recipient=self.get_object()
        # Per-user state never edits imported Gmail labels or deletes BD notifications.
        ConversationRead.objects.update_or_create(actor=request.user,recipient=recipient,defaults={'read_at':None if marked_unread else timezone.now(),'marked_unread':marked_unread})
        return Response(self.get_serializer(self.get_queryset().get(pk=recipient.pk)).data)
    @action(detail=True,methods=['post'],url_path='reply-draft')
    def reply_draft(self,request,pk=None):
        recipient=self.get_object()
        body=serializers.CharField(max_length=50000,trim_whitespace=False).run_validation(request.data.get('body_html'))
        reply_id=serializers.UUIDField().run_validation(request.data.get('reply_id'))
        if not InboxReply.objects.filter(pk=reply_id,message__draft__recipient=recipient,event_kind='reply').exists():raise ValidationError('Reply belongs to a different conversation.')
        expected=request.data.get('expected_revision')
        if expected is not None:expected=serializers.IntegerField(min_value=1).run_validation(expected)
        from .email_services import response_draft
        from .email_views import DraftDetailSerializer
        draft=response_draft(request.user,reply_id,body,expected)
        return Response(DraftDetailSerializer(draft,context={'request':request}).data)
    @action(detail=True,methods=['post'],url_path='status')
    @transaction.atomic
    def set_status(self,request,pk=None):
        global_settings(lock=True);recipient=self.get_object()
        data=ConversationInput(data=request.data);data.is_valid(raise_exception=True);values=data.validated_data
        if not OutboundMessage.objects.filter(draft__recipient=recipient,state='sent').exists():raise ValidationError('Record a sent conversation before tracking meetings or conversion.')
        target=values.get('meeting_status',recipient.meeting_status)
        date=values.get('meeting_at',recipient.meeting_at)
        if target in ['scheduled','completed'] and date is None:raise ValidationError('A scheduled/completed meeting needs its date and time.')
        for key,value in values.items():setattr(recipient,key,value)
        recipient.converted_at=(recipient.converted_at or timezone.now()) if recipient.conversion_status=='converted' else None
        recipient.save();audit(request.user,'conversation_status',recipient,{'meeting_status':recipient.meeting_status,'conversion_status':recipient.conversion_status})
        return Response(self.get_serializer(recipient).data)

def plain_message(message):
    from .email_content import plain_text
    return plain_text(message.approved_content.get('body_html',''))

class SuppressionSerializer(serializers.ModelSerializer):
    class Meta:
        model=Suppression
        fields=['id','email','reason','created_at']
class SuppressionInput(serializers.Serializer):
    email=serializers.EmailField()
    reason=serializers.ChoiceField(choices=['manual','unsubscribe','permanent_bounce'],default='manual')
class SuppressionViewSet(mixins.ListModelMixin,viewsets.GenericViewSet):
    serializer_class=SuppressionSerializer
    permission_classes=[ActiveOutreachUser]
    search_fields=['email']
    ordering=['-created_at','id']
    def get_queryset(self):
        qs=Suppression.objects.all()
        if not self.request.user.is_administrator:qs=qs.filter(email__in=visible(Contact.objects.all(),self.request.user).values('email'))
        return qs
    def create(self,request):
        data=SuppressionInput(data=request.data);data.is_valid(raise_exception=True);values=data.validated_data
        if not request.user.is_administrator and not visible(Contact.objects.all(),request.user).filter(email__iexact=values['email']).exists():raise PermissionDenied('Only your scoped contact addresses can be suppressed.')
        return Response(self.get_serializer(suppress(values['email'],values['reason'],request.user)).data,status=201)

class NotificationSerializer(serializers.ModelSerializer):
    conversation_id=serializers.UUIDField(source='reply.message.draft.recipient_id',read_only=True)
    class Meta:
        model=Notification
        fields=['id','title','is_read','created_at','conversation_id']
class NotificationViewSet(mixins.ListModelMixin,viewsets.GenericViewSet):
    serializer_class=NotificationSerializer
    permission_classes=[ActiveOutreachUser]
    ordering=['-created_at','id']
    def get_queryset(self):
        qs=Notification.objects.filter(owner=self.request.user,reply__message_id__in=message_scope(self.request.user).values('pk')).select_related('reply__message__draft')
        if self.request.query_params.get('real')=='true':qs=qs.filter(reply__simulated=False,reply__message__simulated=False,reply__message__state='sent')
        if self.request.query_params.get('unread')=='true':qs=qs.filter(is_read=False)
        return qs
    @action(detail=True,methods=['post'],url_path='read')
    def read(self,request,pk=None):
        notification=self.get_queryset().filter(pk=pk).first()
        if not notification:raise NotFound()
        notification.is_read=True;notification.save(update_fields=['is_read','updated_at'])
        return Response(self.get_serializer(notification).data)

@api_view(['POST'])
def verify_contact(request,pk):
    with transaction.atomic():
        global_settings(lock=True)
        contact=visible(Contact.objects.select_related('company'),request.user).filter(pk=pk).first()
        if not contact:raise NotFound()
        Company.objects.select_for_update().get(pk=contact.company_id)
        result=MockEmailVerifier().verify(contact.email)
        contact.email_verification_status=result['status'];contact.email_verification_provider='mock'
        contact.email_verified_at=timezone.now() if result['status']=='mock_verified' else None
        contact.save(update_fields=['email_verification_status','email_verification_provider','email_verified_at','updated_at'])
        audit(request.user,'mock_email_verification',contact,{'status':result['status']})
        return Response(result)

class DNSInput(serializers.Serializer):
    spf=serializers.CharField(max_length=4000,allow_blank=True,default='')
    dkim=serializers.CharField(max_length=8000,allow_blank=True,default='')
    dmarc=serializers.CharField(max_length=4000,allow_blank=True,default='')
@api_view(['POST'])
def dns_check(request):
    data=DNSInput(data=request.data);data.is_valid(raise_exception=True)
    return Response(check_records(**data.validated_data))

@csrf_exempt
@api_view(['GET','POST'])
@authentication_classes([])
@permission_classes([AllowAny])
def unsubscribe(request,token):
    try:
        data=signing.loads(token,salt='outreach.unsubscribe')
        message=OutboundMessage.objects.get(pk=data['message'])
    except Exception:return Response({'detail':'Invalid unsubscribe link.'},status=400)
    if request.method=='POST':
        suppress(message.draft.recipient.email,'unsubscribe')
        return HttpResponse('Unsubscribed. No further outreach will be queued for this address.',content_type='text/plain')
    return HttpResponse('<!doctype html><meta charset="utf-8"><title>Unsubscribe · ENTER</title><h1>Unsubscribe from ENTER outreach</h1><p>Confirm below to stop future outreach.</p><form method="post"><button>Unsubscribe</button></form>')
