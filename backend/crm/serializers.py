from django.contrib.auth import get_user_model
from django.utils import timezone
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers
from .models import Company, Contact, Evidence, BusinessSignal, Lead, LeadStatusHistory, AuditEvent
from .normalization import normalize_domain
from .selectors import visible

class ScopedSerializer(serializers.ModelSerializer):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get('request')
        if request:
            for field in self.fields.values():
                if isinstance(field, serializers.PrimaryKeyRelatedField) and field.queryset is not None and field.queryset.model in [Company, Contact, Evidence]:
                    field.queryset = visible(field.queryset, request.user)
    def validate(self, attrs):
        company = self.instance if isinstance(self.instance, Company) else getattr(self.instance, 'company', None)
        if company is None:company=attrs.get('company')
        if company is not None and company.canonical_company_id:
            raise serializers.ValidationError('Retained identity history is read-only. Use the canonical company.')
        if self.instance:
            for name in ['company', 'owner']:
                if name in attrs and attrs[name].pk != getattr(self.instance, name+'_id'):
                    raise serializers.ValidationError({name: 'Relationship cannot be changed here.'})
        return attrs

class CompanySerializer(ScopedSerializer):
    class Meta:
        model = Company
        fields = ['id', 'name', 'domain', 'country', 'sector', 'owner', 'created_at', 'updated_at']
        read_only_fields = ['id', 'owner', 'created_at', 'updated_at']
    def validate_domain(self, value):
        try:
            value = normalize_domain(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages)
        qs = Company.objects.filter(domain=value) if value else Company.objects.none()
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError('Domain unavailable; ask an administrator to review duplicates.')
        return value

class ContactSerializer(ScopedSerializer):
    class Meta:
        model = Contact
        fields = ['id', 'company', 'name', 'title', 'email', 'email_verification_status', 'email_verified_at', 'email_verification_provider', 'source', 'source_url', 'decision_maker_confirmed', 'created_at', 'updated_at']
        read_only_fields = ['id', 'email_verified_at', 'email_verification_provider', 'source', 'source_url', 'decision_maker_confirmed', 'created_at', 'updated_at']
        validators = []
    def validate(self, attrs):
        attrs = super().validate(attrs)
        company = attrs.get('company', getattr(self.instance, 'company', None))
        email = attrs.get('email', getattr(self.instance, 'email', '')).strip().lower()
        qs = Contact.objects.filter(company=company, email__iexact=email)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError({'email': 'Contact already exists for this company.'})
        if attrs.get('email_verification_status') in ['verified', 'mock_verified'] and (attrs.get('email_verification_status')=='verified' or not self.context['request'].user.is_administrator):
            raise serializers.ValidationError({'email_verification_status': 'Use provider verification; manual verified labels are not accepted.'})
        if self.instance and email != self.instance.email:
            attrs['email_verification_status'] = 'unverified'
            attrs['email_verified_at'] = None
            attrs['email_verification_provider'] = ''
            attrs['decision_maker_confirmed'] = False
        attrs['email'] = email
        return attrs

class EvidenceSerializer(ScopedSerializer):
    class Meta:
        model = Evidence
        fields = ['id', 'company', 'source', 'source_url', 'excerpt', 'detected_at', 'published_at', 'verification_status', 'verified_at', 'verified_by', 'created_at', 'updated_at']
        read_only_fields = ['id', 'published_at', 'verified_at', 'verified_by', 'created_at', 'updated_at']
    def validate(self, attrs):
        attrs = super().validate(attrs)
        if attrs.get('detected_at', timezone.now()) > timezone.now():
            raise serializers.ValidationError({'detected_at': 'Detection cannot be in the future.'})
        if self.instance and 'source_url' in attrs and attrs['source_url'] != self.instance.source_url and self.instance.signals.exists():
            raise serializers.ValidationError({'source_url': 'Source is referenced by a signal; create new evidence for a different source.'})
        if 'verification_status' in attrs:
            if not self.context['request'].user.is_administrator:
                if attrs['verification_status'] != 'unverified':
                    raise serializers.ValidationError({'verification_status': 'Administrator verification is required.'})
                if self.instance and self.instance.verification_status != 'unverified':
                    raise serializers.ValidationError('Only an administrator can change verified evidence.')
            if attrs['verification_status'] == 'verified':
                attrs.update(verified_at=timezone.now(), verified_by=self.context['request'].user)
            else:
                attrs.update(verified_at=None, verified_by=None)
        if self.instance and self.instance.verification_status == 'verified' and any(k in attrs for k in ['source', 'source_url', 'excerpt', 'detected_at']):
            # Editing source content always invalidates its old verification.
            attrs.update(verification_status='unverified', verified_at=None, verified_by=None)
        return attrs

class SignalSerializer(ScopedSerializer):
    verification_status = serializers.CharField(source='evidence.verification_status', read_only=True)
    class Meta:
        model = BusinessSignal
        fields = ['id', 'company', 'evidence', 'kind', 'summary', 'decision_maker', 'detected_at', 'verification_status', 'candidate_consent_reference', 'candidate_consent_expires_at', 'candidate_consent_revoked', 'created_at', 'updated_at','is_active','first_seen_at','last_seen_at']
        read_only_fields = ['id', 'created_at', 'updated_at','is_active','first_seen_at','last_seen_at']
    def validate(self, attrs):
        attrs = super().validate(attrs)
        company = attrs.get('company', getattr(self.instance, 'company', None))
        evidence = attrs.get('evidence', getattr(self.instance, 'evidence', None))
        if company and evidence and company.pk != evidence.company_id:
            raise serializers.ValidationError({'evidence': 'Evidence must belong to this company.'})
        if attrs.get('detected_at', timezone.now()) > timezone.now():
            raise serializers.ValidationError({'detected_at': 'Detection cannot be in the future.'})
        obj = BusinessSignal(**{k: getattr(self.instance, k) for k in ['company', 'evidence', 'kind', 'candidate_consent_reference', 'candidate_consent_expires_at', 'candidate_consent_revoked']} if self.instance else {})
        for key, value in attrs.items():
            setattr(obj, key, value)
        if obj.kind == 'talent':
            raise serializers.ValidationError('Record talent research through Discovery; candidate outreach is disabled.')
        try:
            obj.clean()
        except DjangoValidationError as exc:
            raise serializers.ValidationError(getattr(exc, 'message_dict', None) or exc.messages)
        return attrs

class LeadSerializer(ScopedSerializer):
    class Meta:
        model = Lead
        fields = ['id', 'company', 'contact', 'owner', 'status', 'score', 'score_breakdown', 'created_at', 'updated_at']
        read_only_fields = ['id', 'owner', 'status', 'score', 'score_breakdown', 'created_at', 'updated_at']
        validators = []
    def validate(self, attrs):
        attrs = super().validate(attrs)
        company = attrs.get('company', getattr(self.instance, 'company', None))
        contact = attrs.get('contact', getattr(self.instance, 'contact', None))
        if contact and company and contact.company_id != company.pk:
            raise serializers.ValidationError({'contact': 'Contact must belong to this company.'})
        if not self.instance and company and Lead.objects.filter(company=company).exists():
            raise serializers.ValidationError({'company': 'A lead already exists for this company.'})
        return attrs

class TransitionSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Lead.Status.choices)
    reason = serializers.CharField(max_length=1000, allow_blank=False)
class AssignmentSerializer(serializers.Serializer):
    owner = serializers.PrimaryKeyRelatedField(queryset=get_user_model().objects.filter(is_active=True, role='bd'))
class HistorySerializer(serializers.ModelSerializer):
    class Meta:
        model = LeadStatusHistory
        fields = ['id', 'from_status', 'to_status', 'actor', 'reason', 'created_at']
class AuditSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditEvent
        fields = ['id', 'actor', 'action', 'entity_type', 'entity_id', 'metadata', 'created_at']

class QuickLeadSerializer(serializers.Serializer):
    company_name = serializers.CharField(max_length=200)
    domain = serializers.CharField(max_length=300)
    contact_name = serializers.CharField(max_length=200)
    email = serializers.EmailField()
    title = serializers.CharField(max_length=200, allow_blank=True, required=False, default='')
