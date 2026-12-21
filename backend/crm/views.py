from django.db import connection, transaction
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import viewsets, mixins, status
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAdminUser
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError, PermissionDenied
from .models import Company, Contact, Evidence, BusinessSignal, Lead, AuditEvent
from .serializers import (CompanySerializer, ContactSerializer, EvidenceSerializer, SignalSerializer,
                         LeadSerializer, QuickLeadSerializer, TransitionSerializer, AssignmentSerializer, HistorySerializer, AuditSerializer)
from .selectors import visible
from .permissions import ActiveOutreachUser
from . import services

class ScopedViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin,
                    mixins.UpdateModelMixin, viewsets.GenericViewSet):
    permission_classes = [ActiveOutreachUser]
    ordering_fields = ['created_at', 'updated_at']
    ordering = ['-created_at', 'id']
    filter_fields = []
    def get_queryset(self):
        qs = visible(self.queryset.all(), self.request.user)
        if qs.model == Company and self.action == 'list':
            qs = qs.filter(canonical_company__isnull=True)
        for name in self.filter_fields:
            value = self.request.query_params.get(name)
            if value:
                try:
                    qs = qs.filter(**{name: value})
                    # Force field conversion here, returning 400 for malformed UUIDs.
                    str(qs.query)
                except (ValueError, TypeError, DjangoValidationError):
                    raise ValidationError({name: 'Invalid filter value.'})
        return qs
    def locked_scope(self, company):
        company = Company.objects.select_for_update().get(pk=company.pk)
        if not self.request.user.is_administrator and company.owner_id != self.request.user.pk:
            raise PermissionDenied()
        if company.canonical_company_id:
            raise ValidationError('Retained identity history is read-only. Use the canonical company.')
        return company
    @transaction.atomic
    def perform_create(self, serializer):
        model = serializer.Meta.model
        if model == Company:
            serializer.validated_data['owner'] = self.request.user
        else:
            company = self.locked_scope(serializer.validated_data['company'])
            if model == Lead:
                serializer.validated_data['owner'] = company.owner
        services.persist(serializer, self.request.user)
    @transaction.atomic
    def perform_update(self, serializer):
        obj = serializer.instance
        self.locked_scope(obj if isinstance(obj, Company) else obj.company)
        obj.refresh_from_db()
        services.update(serializer, self.request.user)

class CompanyViewSet(ScopedViewSet):
    queryset = Company.objects.all()
    serializer_class = CompanySerializer
    search_fields = ['name', 'domain']
    ordering_fields = ScopedViewSet.ordering_fields + ['name', 'domain']
    filter_fields = ['owner', 'country', 'sector']
class ContactViewSet(ScopedViewSet):
    queryset = Contact.objects.select_related('company')
    serializer_class = ContactSerializer
    search_fields = ['name', 'email', 'title']
    filter_fields = ['company']
class EvidenceViewSet(ScopedViewSet):
    queryset = Evidence.objects.select_related('company')
    serializer_class = EvidenceSerializer
    search_fields = ['source', 'excerpt']
    filter_fields = ['company', 'verification_status']
class SignalViewSet(ScopedViewSet):
    queryset = BusinessSignal.objects.select_related('company', 'evidence')
    serializer_class = SignalSerializer
    search_fields = ['summary']
    filter_fields = ['company', 'kind', 'evidence__verification_status']
class LeadViewSet(ScopedViewSet):
    queryset = Lead.objects.select_related('company', 'contact', 'owner')
    serializer_class = LeadSerializer
    search_fields = ['company__name', 'company__domain']
    filter_fields = ['company', 'owner', 'status']
    ordering_fields = ScopedViewSet.ordering_fields + ['score', 'status']
    @action(detail=False, methods=['post'], url_path='quick-create')
    @transaction.atomic
    def quick_create(self, request):
        data = QuickLeadSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        company_data = CompanySerializer(data={'name': values['company_name'], 'domain': values['domain']}, context={'request': request})
        company_data.is_valid(raise_exception=True)
        company_data.validated_data['owner'] = request.user
        company = services.persist(company_data, request.user)
        contact = Contact.objects.create(company=company, name=values['contact_name'], email=values['email'], title=values['title'])
        services.audit(request.user, 'create', contact)
        lead = Lead.objects.create(company=company, contact=contact, owner=request.user)
        services.audit(request.user, 'create', lead)
        from .models import LeadStatusHistory
        LeadStatusHistory.objects.create(lead=lead, actor=request.user, to_status=lead.status, reason='Lead created')
        return Response(self.get_serializer(lead).data, status=201)

    @action(detail=True, methods=['post'])
    def assign(self, request, pk=None):
        lead = self.get_object()
        if not request.user.is_administrator:
            raise PermissionDenied('Administrator required.')
        serializer = AssignmentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(self.get_serializer(services.assign(lead, request.user, **serializer.validated_data)).data)
    @action(detail=True, methods=['post'])
    def transition(self, request, pk=None):
        lead = self.get_object()
        serializer = TransitionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(self.get_serializer(services.transition(lead, request.user, serializer.validated_data['status'], serializer.validated_data['reason'])).data)
    @action(detail=True, methods=['post'])
    def rescore(self, request, pk=None):
        return Response(self.get_serializer(services.rescore(self.get_object(), request.user)).data)
    @action(detail=True, methods=['get'], url_path='history')
    def history(self, request, pk=None):
        history = self.get_object().status_history.order_by('created_at', 'id')
        page = self.paginate_queryset(history)
        return self.get_paginated_response(HistorySerializer(page, many=True).data)

class AuditViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    serializer_class = AuditSerializer
    queryset = AuditEvent.objects.all()
    permission_classes = [ActiveOutreachUser]
    def get_queryset(self):
        if not self.request.user.is_administrator:
            raise PermissionDenied('Administrator required.')
        return super().get_queryset()

@api_view(['GET'])
@permission_classes([AllowAny])
def liveness(request):
    return Response({'status': 'ok'})

@api_view(['GET'])
@permission_classes([AllowAny])
def readiness(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT current_database()')
            if cursor.fetchone()[0] != connection.settings_dict['NAME']:
                raise RuntimeError('Unexpected database')
            cursor.execute("SELECT to_regclass('accounts_user'), to_regclass('crm_lead')")
            if not all(cursor.fetchone()):
                raise RuntimeError('Migrations pending')
        return Response({'status': 'ready'})
    except Exception:
        return Response({'status': 'unavailable'}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


@api_view(['GET'])
def dashboard(request):
    from django.conf import settings
    from .models import OutboundMessage, InboxReply, CampaignRecipient
    from .delivery import message_scope, global_settings
    leads = visible(Lead.objects.all(), request.user)
    messages=message_scope(request.user)
    totals={}
    for mode,simulated in [('simulated',True),('real',False)]:
        scoped=messages.filter(simulated=simulated)
        recipients=CampaignRecipient.objects.filter(pk__in=scoped.values('draft__recipient_id'))
        totals[mode]={'emails_sent':scoped.filter(state='sent').count(),
            'replies':InboxReply.objects.filter(message_id__in=scoped.values('pk'),event_kind='reply').count(),
            'interested':recipients.filter(reply_status__in=['interested','meeting_requested','hiring_requirement_shared']).values('contact__company_id').distinct().count(),
            'meetings':recipients.filter(meeting_status__in=['scheduled','completed'],meeting_at__isnull=False).count(),
            'conversions':recipients.filter(conversion_status='converted').values('contact__company_id').distinct().count()}
    return Response({'leads': leads.count(), 'qualified': leads.filter(status='qualified').count(),
        'companies': visible(Company.objects.all(), request.user).count(),
        **{key:totals['simulated'][key]+totals['real'][key] for key in totals['simulated']},
        'activity':totals,'sending_enabled':bool(settings.REAL_EMAIL_SENDING_APPROVED and settings.EMAIL_SEND_ENABLED),'integration_mode':'mock','simulation_paused':global_settings().paused,
        'queued':messages.filter(state__in=['queued','retry']).count()})
