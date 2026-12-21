import csv
import io
from django.db import transaction
from django.db.models import Count, Q, Exists, OuterRef
from django.http import HttpResponse
from django.utils import timezone
from django.conf import settings
from rest_framework import viewsets, mixins, serializers
from rest_framework.decorators import action, api_view
from rest_framework.response import Response
from .models import BusinessSignal, DiscoverySchedule, Campaign, CampaignRecipient, Contact
from .serializers import CompanySerializer, EvidenceSerializer, ContactSerializer
from .permissions import ActiveOutreachUser
from .selectors import visible
from .services import audit
from .discovery import DiscoveryInput, ingest, run_discovery, import_csv, parse_csv, mock_rows
from .campaigns import CampaignSerializer, RecipientSerializer, RecipientInput, enroll, eligible_contacts, change_status

class DiscoveryOutput(serializers.ModelSerializer):
    company = CompanySerializer(read_only=True)
    evidence = EvidenceSerializer(read_only=True)
    decision_maker = ContactSerializer(read_only=True)
    outreach_disabled = serializers.SerializerMethodField()
    class Meta:
        model = BusinessSignal
        fields = ['id','company','kind','summary','evidence','detected_at','decision_maker','outreach_disabled','is_active','first_seen_at','last_seen_at','provider','provider_id']
    def get_outreach_disabled(self,obj):
        return obj.kind=='talent'

class CSVInput(serializers.Serializer):
    csv = serializers.CharField(max_length=1_000_000,trim_whitespace=False)

class DiscoveryViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    serializer_class = DiscoveryOutput
    permission_classes = [ActiveOutreachUser]
    search_fields = ['company__name','company__domain','summary','decision_maker__name','decision_maker__email']
    ordering_fields = ['detected_at','company__name','kind']
    ordering = ['-detected_at','id']
    def get_queryset(self):
        qs = visible(BusinessSignal.objects.select_related('company','evidence','decision_maker'),self.request.user)
        if self.request.query_params.get('kind'):
            qs=qs.filter(kind=self.request.query_params['kind'])
        return qs
    def create(self,request):
        data=DiscoveryInput(data=request.data)
        data.is_valid(raise_exception=True)
        obj,counts=ingest(data.validated_data,request.user)
        return Response({'record':self.get_serializer(obj).data,**counts},status=201 if counts['signals_created'] else 200)
    @action(detail=False,methods=['post'])
    def run(self,request):
        return Response(run_discovery(request.user))
    @action(detail=False,methods=['post'],url_path='import-csv')
    def import_file(self,request):
        data=CSVInput(data=request.data);data.is_valid(raise_exception=True)
        return Response(import_csv(data.validated_data['csv'],request.user))
    @action(detail=False,methods=['post'],url_path='preview-csv')
    def preview_file(self,request):
        data=CSVInput(data=request.data);data.is_valid(raise_exception=True)
        rows,errors=parse_csv(data.validated_data['csv'])
        return Response({'valid_rows':len(rows),'errors':errors,'preview':[{'row':n,**r} for n,r in rows[:10]]})
    @action(detail=False,methods=['get'],url_path='sample-csv')
    def sample(self,request):
        rows=mock_rows()
        output=io.StringIO()
        writer=csv.DictWriter(output,fieldnames=list(rows[0]))
        writer.writeheader()
        for row in rows:
            writer.writerow({**row,'detected_at':row['detected_at'].isoformat()})
        response=HttpResponse(output.getvalue(),content_type='text/csv')
        response['Content-Disposition']='attachment; filename="enter-discovery-sample.csv"'
        return response

class ScheduleSerializer(serializers.ModelSerializer):
    source_mode=serializers.SerializerMethodField()
    source_label=serializers.SerializerMethodField()
    def get_source_mode(self,obj):return settings.DISCOVERY_PROVIDER
    def get_source_label(self,obj):return 'GDELT + Greenhouse · Live' if settings.DISCOVERY_PROVIDER=='live' else 'Mock source only'
    class Meta:
        model=DiscoverySchedule
        fields=['enabled','frequency','next_run_at','last_run_at','last_result','source_mode','source_label']
        read_only_fields=['next_run_at','last_run_at','last_result','source_mode','source_label']

@api_view(['GET','PATCH'])
def discovery_schedule(request):
    from django.contrib.auth import get_user_model
    with transaction.atomic():
        get_user_model().objects.select_for_update().get(pk=request.user.pk)
        schedule,_=DiscoverySchedule.objects.get_or_create(owner=request.user)
        if request.method=='PATCH':
            serializer=ScheduleSerializer(schedule,data=request.data,partial=True)
            serializer.is_valid(raise_exception=True)
            # Enabling or changing cadence schedules an immediate first run, then the next interval.
            changed=not schedule.enabled or serializer.validated_data.get('frequency',schedule.frequency)!=schedule.frequency
            serializer.save(next_run_at=timezone.now() if changed else schedule.next_run_at)
            audit(request.user,'discovery_schedule',schedule,dict(serializer.validated_data))
        return Response(ScheduleSerializer(schedule).data)

class CampaignViewSet(mixins.ListModelMixin,mixins.RetrieveModelMixin,mixins.CreateModelMixin,mixins.UpdateModelMixin,viewsets.GenericViewSet):
    serializer_class=CampaignSerializer
    permission_classes=[ActiveOutreachUser]
    search_fields=['name']
    ordering_fields=['name','created_at','status']
    ordering=['-created_at','id']
    def get_queryset(self):
        qs=Campaign.objects.all()
        if not self.request.user.is_administrator:
            qs=qs.filter(owner=self.request.user)
            qs=qs.annotate(recipient_count=Count('recipients',filter=Q(recipients__contact__company__owner=self.request.user)))
        else:
            qs=qs.annotate(recipient_count=Count('recipients'))
        if self.action=='list' and self.request.query_params.get('data')=='real':
            recipients=CampaignRecipient.objects.filter(campaign_id=OuterRef('pk'))
            if not self.request.user.is_administrator:
                recipients=recipients.filter(contact__company__owner=self.request.user)
            real=recipients.exclude(contact__company__domain__iendswith='.example')
            qs=qs.annotate(has_recipients=Exists(recipients),has_real_recipients=Exists(real)).filter(Q(has_recipients=False)|Q(has_real_recipients=True))
        for name in ['kind','status']:
            if self.request.query_params.get(name):qs=qs.filter(**{name:self.request.query_params[name]})
        return qs
    def filter_queryset(self,queryset):
        # A contact-search term on a detail action must not filter the parent campaign name.
        return super().filter_queryset(queryset) if self.action=='list' else queryset
    @transaction.atomic
    def perform_create(self,serializer):
        obj=serializer.save(owner=self.request.user)
        audit(self.request.user,'campaign_create',obj)
    @transaction.atomic
    def perform_update(self,serializer):
        obj=Campaign.objects.select_for_update().get(pk=serializer.instance.pk)
        previous_frequency=obj.frequency
        serializer.instance=obj
        obj=serializer.save()
        if obj.status=='active' and obj.frequency!=previous_frequency:
            from .campaigns import campaign_next_due
            now=timezone.now()
            obj.schedule_anchor_at=now
            obj.next_run_at=campaign_next_due(obj,now) if obj.last_run_at else now
            obj.save(update_fields=['schedule_anchor_at','next_run_at','updated_at'])
        audit(self.request.user,'campaign_update',obj,{'fields':sorted(serializer.validated_data)})
    @action(detail=True,methods=['post'])
    def pause(self,request,pk=None):
        campaign=self.get_object()
        change_status(campaign.pk,request.user,'paused')
        return Response(self.get_serializer(self.get_queryset().get(pk=pk)).data)
    @action(detail=True,methods=['post'])
    def resume(self,request,pk=None):
        campaign=self.get_object()
        change_status(campaign.pk,request.user,'active')
        return Response(self.get_serializer(self.get_queryset().get(pk=pk)).data)
    @action(detail=True,methods=['get','post'])
    def recipients(self,request,pk=None):
        campaign=self.get_object()
        if request.method=='POST':
            data=RecipientInput(data=request.data);data.is_valid(raise_exception=True)
            return Response(enroll(campaign.pk,request.user,data.validated_data['contacts']))
        qs=campaign.recipients.select_related('contact__company').order_by('created_at','id')
        if not request.user.is_administrator:qs=qs.filter(contact__company__owner=request.user)
        page=self.paginate_queryset(qs)
        return self.get_paginated_response(RecipientSerializer(page,many=True).data)
    @action(detail=True,methods=['get'],url_path='eligible-contacts')
    def eligible(self,request,pk=None):
        campaign=self.get_object()
        qs=eligible_contacts(request.user,campaign)
        if request.query_params.get('search'):
            search=request.query_params['search']
            qs=qs.filter(Q(company__name__icontains=search)|Q(name__icontains=search)|Q(email__icontains=search))
        qs=qs.order_by('company__name','name','id')
        page=self.paginate_queryset(qs)
        # Include company name so recipient picking needs no extra API calls.
        result=[{**ContactSerializer(contact).data,'company_name':contact.company.name} for contact in page]
        return self.get_paginated_response(result)
