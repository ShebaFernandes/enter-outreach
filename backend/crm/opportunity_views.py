from datetime import timedelta
from django.conf import settings
from django.db import transaction
from django.db.models import Q, Exists, OuterRef, Prefetch
from django.utils import timezone
from rest_framework import mixins, viewsets, serializers
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError, PermissionDenied
from .permissions import ActiveOutreachUser
from .models import Company, Contact, Evidence, BusinessSignal, Lead, AuditEvent, ProviderUsage, Campaign
from .serializers import ContactSerializer
from .discovery_views import DiscoveryOutput
from .opportunities import company_query,readiness,qualify,review_evidence,select_contact,workflow,KINDS,current_signal_query
from .discovery import DiscoveryInput,ingest
from .services import audit

class OpportunityInput(serializers.Serializer):
    company_name=serializers.CharField(max_length=200)
    domain=serializers.CharField(max_length=300)
    kind=serializers.ChoiceField(choices=KINDS)
    source_url=serializers.URLField(max_length=1000)
    evidence=serializers.CharField(max_length=10000)

class OpportunitySerializer(serializers.ModelSerializer):
    primary_contact=serializers.SerializerMethodField()
    triggers=serializers.SerializerMethodField()
    opportunity_status=serializers.CharField(read_only=True)
    readiness=serializers.SerializerMethodField()
    signal_count=serializers.SerializerMethodField()
    is_demo=serializers.SerializerMethodField()
    workflow=serializers.SerializerMethodField()
    signals=serializers.SerializerMethodField()
    class Meta:
        model=Company
        fields=['id','name','domain','country','sector','is_previous_client','greenhouse_board','lever_board','primary_contact','triggers','opportunity_status','readiness','signal_count','is_demo','workflow','signals','created_at']
    def get_workflow(self,obj):return workflow(obj)
    def get_signals(self,obj):return DiscoveryOutput([s for s in getattr(obj,'filtered_signals',obj.signals.all()) if s.kind in KINDS],many=True).data
    def get_primary_contact(self,obj):
        lead=next(iter(obj.leads.all()),None)
        return ContactSerializer(lead.contact).data if lead and lead.contact else None
    def get_triggers(self,obj):return list(dict.fromkeys(s.kind for s in getattr(obj,'filtered_signals',obj.signals.all()) if s.kind in KINDS and s.is_active))
    def get_readiness(self,obj):return readiness(obj)
    def get_signal_count(self,obj):return len([s for s in getattr(obj,'filtered_signals',obj.signals.all()) if s.kind in KINDS])
    def get_is_demo(self,obj):return bool(obj.domain and obj.domain.endswith('.example'))

class OpportunitiesViewSet(mixins.ListModelMixin,mixins.RetrieveModelMixin,viewsets.GenericViewSet):
    permission_classes=[ActiveOutreachUser]
    serializer_class=OpportunitySerializer
    # Filtering is explicit so detail URLs cannot be filtered into other owners' records.
    filter_backends=[]
    def get_queryset(self):return company_query(self.request.user)
    def get_object(self):
        obj=super().get_object()
        if obj.canonical_company_id and self.action!='retrieve':
            raise ValidationError('This record is retained identity history. Use the canonical company; historical records cannot be changed here.')
        return obj
    def filtered(self):
        qs=self.get_queryset().filter(canonical_company__isnull=True);p=self.request.query_params
        if p.get('kind') and p['kind'] not in KINDS:raise ValidationError('Invalid trigger.')
        if p.get('status') and p['status'] not in ['discovered','needs_review','needs_contact','qualified','ready','in_outreach','disqualified']:raise ValidationError('Invalid opportunity status.')
        for key,limit in [('search',200),('location',100),('source',200)]:
            if len(p.get(key,''))>limit:raise ValidationError(f'{key.capitalize()} is too long.')
        evidence=p.get('evidence','')
        if evidence not in ['', 'unverified','verified','rejected']:raise ValidationError('Invalid evidence status.')
        demo=p.get('data','real')
        if demo=='real':qs=qs.exclude(domain__iendswith='.example')
        elif demo=='demo':qs=qs.filter(domain__iendswith='.example')
        elif demo!='all':raise ValidationError('Invalid data filter.')
        if p.get('location'):qs=qs.filter(country__iexact=p['location'])
        if p.get('status'):qs=qs.filter(opportunity_status=p['status'])
        # All signal filters must match the SAME evidence record, not unrelated vacancies.
        signals=BusinessSignal.objects.filter(kind__in=KINDS)
        if p.get('kind'):signals=signals.filter(kind=p['kind'],is_active=True)
        if p.get('source'):signals=signals.filter(evidence__source=p['source'])
        if evidence:signals=signals.filter(evidence__verification_status=evidence)
        period=p.get('period','recent');now=timezone.now()
        if period in ['recent','historical']:
            current=current_signal_query(now)
            signals=signals.filter(current) if period=='recent' else signals.exclude(current)
        elif period in ['7days','30days']:
            since=now-timedelta(days=7 if period=='7days' else 30)
            # Explicit dated filters use publication or first-observation dates only.
            # A newly detected article with an unknown publication date is not backdated.
            signals=signals.filter(Q(evidence__published_at__gte=since)|Q(evidence__published_at__isnull=True,first_seen_at__gte=since))
        elif period!='all':raise ValidationError('Invalid time filter.')
        match=Exists(signals.filter(company_id=OuterRef('pk')))
        qs=qs.annotate(matches_signal=match)
        if period in ['recent','all'] and not any(p.get(k) for k in ['kind','source','evidence']) and p.get('discovery')!='true':qs=qs.filter(Q(matches_signal=True)|Q(signals__isnull=True))
        else:qs=qs.filter(matches_signal=True)
        if p.get('search'):
            search=p['search'];company_match=Q(name__icontains=search)|Q(domain__icontains=search)
            search_signals=signals.filter(Q(summary__icontains=search)|Q(evidence__excerpt__icontains=search))
            qs=qs.filter(company_match|Q(contacts__name__icontains=search)|Q(contacts__email__icontains=search)|Q(Exists(search_signals.filter(company_id=OuterRef('pk')))))
        return qs.distinct().prefetch_related(Prefetch('signals',queryset=signals.select_related('evidence','decision_maker'),to_attr='filtered_signals'))
    @action(detail=False,methods=['get'],url_path='filter-options')
    def filter_options(self,request):
        qs=self.get_queryset()
        return Response({'locations':list(qs.exclude(country='').order_by('country').values_list('country',flat=True).distinct()),
            'sources':list(Evidence.objects.filter(company__in=qs.values('pk')).exclude(source='').order_by('source').values_list('source',flat=True).distinct())})
    def list(self,request):
        qs=self.filtered()
        metric=request.query_params.get('metric','')
        if metric=='review':qs=qs.filter(opportunity_status='needs_review')
        elif metric=='contact':qs=qs.filter(reviewed=True,handed_off=False,leads__contact__isnull=True).exclude(leads__status='disqualified')
        elif metric=='new':qs=qs.filter(opportunity_status__in=['discovered','needs_contact'])
        elif metric=='verified':qs=qs.filter(has_verified_contact=True)
        elif metric=='ready':qs=qs.filter(ready=True,handed_off=False)
        elif metric not in ['', 'companies']:raise ValidationError('Invalid metric.')
        order=request.query_params.get('ordering','-created_at')
        if order not in ['name','-name','created_at','-created_at','opportunity_status','business_priority']:raise ValidationError('Invalid sort.')
        if order=='business_priority':
            from .opportunities import prioritised_companies
            qs=prioritised_companies(qs)
        page=self.paginate_queryset(qs.order_by(order,'-created_at','id'))
        return self.get_paginated_response(self.get_serializer(page,many=True).data)
    @action(detail=False,methods=['get'])
    def metrics(self,request):
        qs=self.filtered()
        return Response({'companies':qs.count(),'review':qs.filter(opportunity_status='needs_review').count(),'contact':qs.filter(reviewed=True,handed_off=False,leads__contact__isnull=True).exclude(leads__status='disqualified').count(),'ready':qs.filter(ready=True,handed_off=False).count()})
    def retrieve(self,request,pk=None):
        from .contact_providers import availability,ranked_contacts,contact_search_gate,hunter_search_summary
        obj=self.get_object();lead=next(iter(obj.leads.all()),None)
        from .company_reconciliation import identity_history
        return Response({**self.get_serializer(obj).data,'canonical_company':str(obj.canonical_company_id) if obj.canonical_company_id else None,'identity_history':identity_history(obj,request.user),'signals':DiscoveryOutput([s for s in obj.signals.all() if s.kind in KINDS],many=True).data,
            'contacts':[{**ContactSerializer(c).data,'recommendation':reason,'recommendation_score':score} for c,score,reason in ranked_contacts(obj)],'score':lead.score if lead else 0,'can_review':request.user.is_administrator,'contact_provider':{'search':contact_search_gate(obj,request.user),'last_search':hunter_search_summary(obj),'verify':availability(request.user,'hunter','1')}})
    def create(self,request):
        d=OpportunityInput(data=request.data);d.is_valid(raise_exception=True)
        row=DiscoveryInput(data={**d.validated_data,'source':'Manual research','detected_at':timezone.now()});row.is_valid(raise_exception=True)
        signal,counts=ingest(row.validated_data,request.user)
        return Response({'id':str(signal.company_id),**counts},status=201 if counts['companies_created'] else 200)
    @action(detail=True,methods=['patch'])
    def overview(self,request,pk=None):
        company=self.get_object()
        class Input(serializers.Serializer):
            country=serializers.CharField(max_length=100,required=False,allow_blank=True)
            sector=serializers.CharField(max_length=100,required=False,allow_blank=True)
            greenhouse_board=serializers.RegexField(r'^[a-zA-Z0-9_-]*$',max_length=100,required=False,allow_blank=True)
            lever_board=serializers.RegexField(r'^[a-zA-Z0-9_-]*$',max_length=100,required=False,allow_blank=True)
        d=Input(data=request.data);d.is_valid(raise_exception=True)
        with transaction.atomic():
            Company.objects.filter(pk=company.pk).update(**d.validated_data);audit(request.user,'opportunity_details',company,{'fields':list(d.validated_data)})
        return Response({'saved':True})
    @action(detail=True,methods=['post'])
    def qualify(self,request,pk=None):
        qualify(self.get_object(),request.user,request.data.get('status'));return self.retrieve(request,pk)
    @action(detail=True,methods=['post'],url_path='review-evidence')
    def review(self,request,pk=None):
        company=self.get_object()
        class Input(serializers.Serializer):
            evidence_id=serializers.UUIDField()
            status=serializers.ChoiceField(choices=['verified','rejected','unverified'])
            note=serializers.CharField(max_length=1000)
        d=Input(data=request.data);d.is_valid(raise_exception=True)
        review_evidence(company,request.user,**d.validated_data);return self.retrieve(request,pk)
    @action(detail=True,methods=['post'])
    def contacts(self,request,pk=None):
        company=self.get_object()
        class Input(serializers.Serializer):
            name=serializers.CharField(max_length=200)
            title=serializers.CharField(max_length=200,required=False,default='',allow_blank=True)
            email=serializers.EmailField()
            source_url=serializers.URLField(max_length=1000)
        d=Input(data=request.data);d.is_valid(raise_exception=True);v=d.validated_data
        with transaction.atomic():
            Company.objects.select_for_update().get(pk=company.pk)
            c,new=Contact.objects.get_or_create(company=company,email__iexact=v['email'],defaults={**v,'source':'Manual research'})
            if new:audit(request.user,'contact_added',c)
        return Response({'id':str(c.pk),'created':new})
    @action(detail=True,methods=['post'],url_path='primary-contact')
    def primary(self,request,pk=None):
        company=self.get_object()
        class Input(serializers.Serializer):
            contact_id=serializers.UUIDField()
            confirmed=serializers.BooleanField()
        d=Input(data=request.data);d.is_valid(raise_exception=True)
        select_contact(company,request.user,**d.validated_data);return self.retrieve(request,pk)
    @action(detail=True,methods=['post'],url_path='find-contacts')
    def find(self,request,pk=None):
        from .contact_providers import find_contacts
        return Response(find_contacts(self.get_object(),request.user,request.data.get('confirm_credits') is True))
    @action(detail=True,methods=['post'],url_path='verify-contact')
    def verify(self,request,pk=None):
        from .contact_providers import verify_email
        company=self.get_object()
        contact_id=serializers.UUIDField().run_validation(request.data.get('contact_id'))
        try:c=company.contacts.get(pk=contact_id)
        except (Contact.DoesNotExist,ValueError,TypeError):raise ValidationError('Choose a company contact.')
        return Response(verify_email(company,c,request.user,request.data.get('confirm_credits') is True))
    @action(detail=True,methods=['get'])
    def history(self,request,pk=None):
        c=self.get_object();ids=[str(c.pk)]+[str(v) for v in c.contacts.values_list('pk',flat=True)]+[str(v) for v in c.evidence.values_list('pk',flat=True)]+[str(v) for v in c.signals.values_list('pk',flat=True)]+[str(v) for v in c.leads.values_list('pk',flat=True)]+[str(v) for v in ProviderUsage.objects.filter(company=c).values_list('pk',flat=True)]
        events=AuditEvent.objects.filter(entity_id__in=ids).select_related('actor').order_by('-created_at')
        page=self.paginate_queryset(events)
        return self.get_paginated_response([{'id':str(e.pk),'action':e.action,'at':e.created_at,'actor':e.actor.username,'metadata':e.metadata} for e in page])
    @action(detail=True,methods=['get'])
    def communications(self,request,pk=None):
        from .delivery import message_scope
        c=self.get_object();qs=message_scope(request.user).filter(draft__recipient__contact__company=c).select_related('draft').order_by('-created_at')
        page=self.paginate_queryset(qs)
        return self.get_paginated_response([{'id':str(m.pk),'subject':m.draft.subject,'state':m.state,'at':m.created_at,'simulated':m.simulated} for m in page])
    @action(detail=True,methods=['post'],url_path='prepare-outreach')
    def prepare(self,request,pk=None):
        from .campaigns import enroll
        from .selectors import visible
        company=self.get_object()
        campaign_id=serializers.UUIDField().run_validation(request.data['campaign_id']) if request.data.get('campaign_id') else None
        with transaction.atomic():
            campaign=None
            if campaign_id:
                try:campaign=Campaign.objects.select_for_update().get(pk=campaign_id)
                except Campaign.DoesNotExist:raise ValidationError('Choose a campaign.')
                if not request.user.is_administrator and campaign.owner_id!=request.user.pk:raise ValidationError('Campaign unavailable.')
            Company.objects.select_for_update().get(pk=company.pk)
            try:company=company_query(request.user).get(pk=company.pk)
            except Company.DoesNotExist:raise ValidationError('Company ownership changed.')
            if not company.ready:raise ValidationError(readiness(company)['reasons'])
            existing=workflow(company)['campaign_id']
            if existing:return Response({'campaign_id':existing,'contact_id':str(company.leads.get().contact_id),'added':0,'duplicates':1})
            if campaign is None:
                kind=next((s.kind for s in company.signals.all() if s.is_active and s.evidence.verification_status=='verified'),'niche_hiring')
                kind={'niche_hiring':'active_hiring','long_open':'hard_to_fill'}.get(kind,kind)
                campaign=Campaign.objects.create(name=f'{company.name} · Outreach',kind=kind,frequency='once',follow_up_days=[4,7,14],owner=company.owner)
            lead=company.leads.get();result=enroll(campaign.pk,request.user,[lead.contact_id]);audit(request.user,'prepare_outreach',company,{'campaign':str(campaign.pk),'contact':str(lead.contact_id)})
        return Response({'campaign_id':str(campaign.pk),'contact_id':str(lead.contact_id),**result})
    @action(detail=False,methods=['get'],url_path='providers')
    def providers(self,request):
        from .models import DiscoverySchedule
        schedule=DiscoverySchedule.objects.filter(owner=request.user).first();last=schedule.last_result if schedule else {}
        reports=last.get('source_reports',[])
        result=[]
        for name in ['Greenhouse','Lever','GDELT','News','Hunter','TheirStack']:
            reports_for=[r for r in reports if r.get('provider')==name]
            u=ProviderUsage.objects.filter(provider=name.lower(),actor=request.user).order_by('-created_at').first()
            state='not_tested';success=None;detail='';last_attempt=None;next_check=None;last_http_status=None
            if reports_for:
                state='error' if any(r.get('status')=='error' for r in reports_for) else ('cooldown' if all(r.get('status')=='cooldown' for r in reports_for) else ('verified' if any(r.get('status')=='ok' for r in reports_for) else 'not_tested'))
                if state=='verified' and all(r.get('jobs_observed',r.get('potential_signals',0))==0 for r in reports_for):state='empty'
                success=last.get('provider_success',{}).get(name)
                detail='; '.join(r.get('detail') or (str(r.get('jobs_observed',r.get('potential_signals',0)))+' observed · '+str(r.get('jobs_available',r.get('articles_returned',0)))+' returned') for r in reports_for)
            if u:state='verified' if u.state=='succeeded' else 'error';success=u.created_at if u.state=='succeeded' else None;detail=u.detail
            if name=='GDELT':
                from .delivery import global_settings
                control=global_settings().discovery_state.get('gdelt',{})
                last_attempt=control.get('last_attempt_at')
                last_http_status=control.get('last_status')
                allowed=timezone.datetime.fromisoformat(control['next_allowed_at']) if control.get('next_allowed_at') else timezone.now()
                if schedule and schedule.enabled:next_check=max(schedule.next_run_at,allowed,timezone.now())
                if control.get('status')=='error':
                    state='cooldown' if allowed>timezone.now() else 'error'
                    detail=control.get('error','Unavailable')
                elif control.get('status')=='ok':
                    state='verified';detail='HTTP '+str(last_http_status or 200)
                elif control.get('status')=='running':state='running';detail='Check in progress'
                success=control.get('last_success_at') or success
            configured=name not in ['Hunter','TheirStack'] or bool(getattr(settings,name.upper()+'_API_KEY',''))
            if not configured:state='key_required'
            usage=ProviderUsage.objects.filter(provider=name.lower(),actor=request.user,created_at__gte=timezone.now().replace(day=1,hour=0,minute=0,second=0,microsecond=0))
            credits=sum((v.actual_credits if v.actual_credits is not None else v.reserved_credits) for v in usage)
            result.append({'provider':name,'status':state,'last_success':success,'detail':detail,'credits_used_or_reserved':str(credits),'last_attempt':last_attempt,'next_check_at':next_check,'last_http_status':last_http_status})
        return Response({'providers':result,'last_success':last.get('last_success'),'next_run_at':schedule.next_run_at if schedule and schedule.enabled else None,'new_companies':last.get('companies_created',0),'running':last.get('running',False),'scheduler_error':last.get('error','')})
    @action(detail=False,methods=['post'],url_path='broader-discovery')
    def broader(self,request):
        from .opportunity_discovery import broader_discovery
        return Response(broader_discovery(request.user,request.data.get('confirm_credits') is True))
    @action(detail=False,methods=['post'],url_path='previous-clients')
    def previous(self,request):
        from .opportunity_discovery import import_clients
        class Input(serializers.Serializer):csv=serializers.CharField(max_length=1_000_000,trim_whitespace=False)
        d=Input(data=request.data);d.is_valid(raise_exception=True)
        return Response(import_clients(d.validated_data['csv'],request.user))

    @action(detail=False,methods=['post'],url_path='preview-clients')
    def preview_clients(self,request):
        from .opportunity_discovery import import_clients
        class Input(serializers.Serializer):csv=serializers.CharField(max_length=1_000_000,trim_whitespace=False)
        d=Input(data=request.data);d.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                counts=import_clients(d.validated_data['csv'],request.user)
                transaction.set_rollback(True)
            return Response({'valid_rows':counts['created']+counts['updated'],'duplicates':counts['updated'],'errors':[]})
        except (ValidationError,PermissionDenied) as e:
            def messages(value,prefix=''):
                if isinstance(value,dict):return [m for k,v in value.items() for m in messages(v,prefix+k.replace('_',' ')+': ')]
                if isinstance(value,list):return [m for v in value for m in messages(v,prefix)]
                return [prefix+str(value)]
            return Response({'valid_rows':0,'duplicates':0,'errors':messages(e.detail)})
    @action(detail=False,methods=['get'],url_path='clients-template')
    def clients_template(self,request):
        from django.http import HttpResponse
        response=HttpResponse('company_name,domain,country,sector,greenhouse_board,lever_board\n',content_type='text/csv')
        response['Content-Disposition']='attachment; filename="previous-clients.csv"'
        return response
