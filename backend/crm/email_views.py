from django.db import transaction
from django.db.models import Q
from rest_framework import serializers, viewsets, mixins
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError, NotFound, APIException
from .models import EmailTemplate, EmailDraft, EmailApproval, BusinessSignal, Campaign, CampaignRecipient
from .permissions import ActiveOutreachUser
from .services import audit
from .email_content import VARIABLES, validate_content, render_email
from .email_services import (draft_scope,recipient_scope,template_for,locked_recipient,eligibility_error,
    build_context,generate_draft,edit_draft,decide,review_errors)
from . import email_ai
from .campaigns import enroll

class ContextInput(serializers.Serializer):
    sender_name=serializers.CharField(max_length=150,required=False,allow_blank=True)
    hiring_requirement=serializers.CharField(max_length=2000,required=False,allow_blank=True)
    previous_interaction=serializers.CharField(max_length=2000,required=False,allow_blank=True)

class GenerateInput(serializers.Serializer):
    recipients=serializers.ListField(child=serializers.UUIDField(),min_length=1,max_length=50)
    template_id=serializers.UUIDField(required=False,allow_null=True)
    context=ContextInput(required=False,default=dict)

class PreviewInput(serializers.Serializer):
    recipient_id=serializers.UUIDField()
    template_id=serializers.UUIDField(required=False,allow_null=True)
    context=ContextInput(required=False,default=dict)

class RevisionInput(serializers.Serializer):
    expected_revision=serializers.IntegerField(min_value=1)
    template_id=serializers.UUIDField(required=False,allow_null=True)
    context=ContextInput(required=False)

class EditInput(serializers.Serializer):
    expected_revision=serializers.IntegerField(min_value=1)
    subject=serializers.CharField(max_length=250,required=False)
    body_html=serializers.CharField(max_length=50000,required=False,trim_whitespace=False)
    cta_label=serializers.CharField(max_length=100,required=False,allow_blank=True)
    cta_url=serializers.URLField(max_length=1000,required=False,allow_blank=True)

class DecisionInput(serializers.Serializer):
    expected_revision=serializers.IntegerField(min_value=1)
    decision=serializers.ChoiceField(choices=['approved','rejected'])
    reason=serializers.CharField(max_length=1000,allow_blank=True,required=False,default='')

class BulkItem(DecisionInput):
    id=serializers.UUIDField()
class BulkDecisions(serializers.Serializer):
    items=BulkItem(many=True,allow_empty=False,max_length=25)

class TemplateSerializer(serializers.ModelSerializer):
    class Meta:
        model=EmailTemplate
        fields=['id','name','kind','subject','body_html','cta_label','cta_url','owner','created_at','updated_at']
        read_only_fields=['id','owner','created_at','updated_at']
    def validate(self,attrs):
        values={key:attrs.get(key,getattr(self.instance,key,'')) for key in ['subject','body_html','cta_label','cta_url']}
        attrs['body_html']=validate_content(values['subject'],values['body_html'],values['cta_label'],values['cta_url'],template=True)
        return attrs

class ApprovalSerializer(serializers.ModelSerializer):
    actor_name=serializers.CharField(source='actor.username',read_only=True)
    class Meta:
        model=EmailApproval
        fields=['id','revision','decision','reason','actor_name','created_at','content_snapshot']

class DraftSerializer(serializers.ModelSerializer):
    delivery_state=serializers.SerializerMethodField()
    follow_up_due_at=serializers.SerializerMethodField()
    campaign_name=serializers.CharField(source='recipient.campaign.name',read_only=True)
    campaign_id=serializers.UUIDField(source='recipient.campaign_id',read_only=True)
    company_name=serializers.CharField(source='recipient.contact.company.name',read_only=True)
    contact_name=serializers.CharField(source='recipient.contact.name',read_only=True)
    recipient_email=serializers.CharField(source='recipient.email',read_only=True)
    class Meta:
        model=EmailDraft
        fields=['id','recipient','template','campaign_id','campaign_name','company_name','contact_name','recipient_email','subject','status','revision','step','provider','updated_at','delivery_state','follow_up_due_at']

    def get_delivery_state(self,obj):
        delivery=getattr(obj,'delivery',None)
        return delivery.state if delivery else None
    def get_follow_up_due_at(self,obj):
        delivery=getattr(obj,'delivery',None)
        return delivery.due_at if delivery and obj.step else None

class DraftDetailSerializer(DraftSerializer):
    preview_html=serializers.SerializerMethodField()
    validation_errors=serializers.SerializerMethodField()
    approvals=ApprovalSerializer(many=True,read_only=True)
    class Meta(DraftSerializer.Meta):
        fields=DraftSerializer.Meta.fields+['body_html','cta_label','cta_url','context_snapshot','generation_inputs','usage','preview_html','validation_errors','approvals']
    def get_preview_html(self,obj):return render_email(obj.subject,obj.body_html,obj.cta_label,obj.cta_url)
    def get_validation_errors(self,obj):return review_errors(obj,self.context['request'].user) if obj.status=='pending' else []

class TemplateViewSet(mixins.ListModelMixin,mixins.RetrieveModelMixin,mixins.CreateModelMixin,mixins.UpdateModelMixin,viewsets.GenericViewSet):
    serializer_class=TemplateSerializer
    permission_classes=[ActiveOutreachUser]
    search_fields=['name','subject']
    ordering=['-updated_at','id']
    def get_queryset(self):
        qs=EmailTemplate.objects.all()
        if not self.request.user.is_administrator:qs=qs.filter(owner=self.request.user)
        if self.request.query_params.get('kind'):qs=qs.filter(kind=self.request.query_params['kind'])
        return qs
    @transaction.atomic
    def perform_create(self,serializer):
        obj=serializer.save(owner=self.request.user);audit(self.request.user,'template_create',obj)
    @transaction.atomic
    def perform_update(self,serializer):
        serializer.instance=EmailTemplate.objects.select_for_update().get(pk=serializer.instance.pk)
        obj=serializer.save();audit(self.request.user,'template_edit',obj)
    @action(detail=False,methods=['post'])
    def preview(self,request):
        serializer=TemplateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data=serializer.validated_data
        return Response({'preview_html':render_email(data['subject'],data['body_html'],data.get('cta_label',''),data.get('cta_url',''))})
    @action(detail=False,methods=['get'])
    def variables(self,request):return Response({'variables':VARIABLES,'provider':'mock','sending_enabled':False})

class DraftViewSet(mixins.ListModelMixin,mixins.RetrieveModelMixin,viewsets.GenericViewSet):
    permission_classes=[ActiveOutreachUser]
    search_fields=['subject','recipient__contact__company__name','recipient__email']
    ordering=['-updated_at','id']
    def get_queryset(self):
        qs=draft_scope(self.request.user).prefetch_related('approvals__actor')
        if self.request.query_params.get('status'):qs=qs.filter(status=self.request.query_params['status'])
        campaign_id=self.request.query_params.get('campaign')
        if campaign_id:
            field=serializers.UUIDField();campaign_id=field.run_validation(campaign_id)
            qs=qs.filter(recipient__campaign_id=campaign_id)
        return qs
    def get_serializer_class(self):return DraftDetailSerializer if self.action in ['retrieve','partial_update','update','regenerate','decision'] else DraftSerializer
    def partial_update(self,request,pk=None):
        self.get_object()
        data=EditInput(data=request.data);data.is_valid(raise_exception=True)
        values=dict(data.validated_data);expected=values.pop('expected_revision')
        draft=edit_draft(request.user,pk,expected,values)
        return Response(DraftDetailSerializer(draft,context={'request':request}).data)
    @action(detail=False,methods=['post'])
    def generate(self,request):
        data=GenerateInput(data=request.data);data.is_valid(raise_exception=True)
        values=data.validated_data
        template_for(request.user,values.get('template_id'))
        results=[]
        for recipient_id in dict.fromkeys(values['recipients']):
            try:
                draft,created=generate_draft(request.user,recipient_id,values.get('template_id'),values['context'])
                results.append({'recipient':str(recipient_id),'id':str(draft.pk),'created':created,'revision':draft.revision})
            except APIException as exc:results.append({'recipient':str(recipient_id),'error':exc.detail})
        return Response({'results':results})
    @action(detail=False,methods=['post'])
    def preview(self,request):
        data=PreviewInput(data=request.data);data.is_valid(raise_exception=True)
        values=data.validated_data
        recipient=recipient_scope(request.user).filter(pk=values['recipient_id']).first()
        if not recipient:raise NotFound()
        error=eligibility_error(recipient,request.user)
        if error:raise ValidationError(error)
        context=build_context(recipient,request.user,values['context'])
        template=template_for(request.user,values.get('template_id'))
        if template:
            from .email_content import merge
            content=merge(template.subject,template.body_html,context['variables'],template.cta_label,template.cta_url)
        else:content,_=email_ai.generate(context,1)
        return Response({**content,'preview_html':render_email(**content),'context_snapshot':context})
    @action(detail=True,methods=['post'])
    def regenerate(self,request,pk=None):
        original=self.get_object()
        data=RevisionInput(data=request.data);data.is_valid(raise_exception=True)
        values=data.validated_data
        draft,_=generate_draft(request.user,original.recipient_id,values.get('template_id',original.template_id),
            values.get('context',original.generation_inputs),revise=True,expected_revision=values['expected_revision'],step=original.step)
        return Response(DraftDetailSerializer(draft,context={'request':request}).data)
    @action(detail=True,methods=['post'])
    def decision(self,request,pk=None):
        self.get_object();data=DecisionInput(data=request.data);data.is_valid(raise_exception=True)
        draft=decide(request.user,pk,**data.validated_data)
        return Response(DraftDetailSerializer(draft,context={'request':request}).data)
    @action(detail=False,methods=['post'],url_path='bulk-decision')
    def bulk_decision(self,request):
        data=BulkDecisions(data=request.data);data.is_valid(raise_exception=True)
        results=[]
        for item in data.validated_data['items']:
            values=dict(item);draft_id=values.pop('id')
            try:
                draft=decide(request.user,draft_id,**values)
                results.append({'id':str(draft_id),'status':draft.status,'revision':draft.revision})
            except APIException as exc:results.append({'id':str(draft_id),'error':exc.detail})
        return Response({'results':results})
    @action(detail=False,methods=['get'])
    def recipients(self,request):
        qs=recipient_scope(request.user).order_by('campaign__name','contact__company__name','id')
        if request.query_params.get('campaign'):
            campaign_id=serializers.UUIDField().run_validation(request.query_params['campaign'])
            qs=qs.filter(campaign_id=campaign_id)
        if request.query_params.get('search'):
            term=request.query_params['search'];qs=qs.filter(Q(contact__company__name__icontains=term)|Q(email__icontains=term))
        page=self.paginate_queryset(qs)
        return self.get_paginated_response([{'id':str(r.pk),'company_name':r.contact.company.name,'contact_name':r.contact.name,'email':r.email,'campaign_name':r.campaign.name} for r in page])
    @action(detail=False,methods=['post'],url_path='from-discovery')
    @transaction.atomic
    def from_discovery(self,request):
        class Input(serializers.Serializer):
            signal_id=serializers.UUIDField()
            campaign_id=serializers.UUIDField()
        data=Input(data=request.data);data.is_valid(raise_exception=True)
        from .selectors import visible
        signal=visible(BusinessSignal.objects.select_related('company','decision_maker'),request.user).filter(pk=data.validated_data['signal_id']).first()
        campaign_qs=Campaign.objects.all()
        if not request.user.is_administrator:campaign_qs=campaign_qs.filter(owner=request.user)
        campaign=campaign_qs.filter(pk=data.validated_data['campaign_id']).first()
        if not signal or not campaign:raise NotFound()
        if not signal.decision_maker_id:raise ValidationError('Choose a discovery record with a decision-maker, or select its contact in Campaigns.')
        enroll(campaign.pk,request.user,[signal.decision_maker_id])
        recipient=CampaignRecipient.objects.get(campaign=campaign,contact=signal.decision_maker)
        draft,created=generate_draft(request.user,recipient.pk)
        return Response({'id':str(draft.pk),'created':created})
