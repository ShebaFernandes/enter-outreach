from django.contrib import admin
from django.urls import include, path
from rest_framework.routers import DefaultRouter
from accounts.views import CsrfView, LoginView, LogoutView, MeView
from crm.views import CompanyViewSet, ContactViewSet, EvidenceViewSet, SignalViewSet, LeadViewSet, AuditViewSet, liveness, readiness, dashboard
from crm.schema import schema_view, documentation
from crm.discovery_views import DiscoveryViewSet, CampaignViewSet, discovery_schedule
from crm.email_views import DraftViewSet, TemplateViewSet
from crm.delivery_views import (AccountViewSet, MessageViewSet, ReplyViewSet, ConversationViewSet, SuppressionViewSet, NotificationViewSet, delivery_settings, verify_contact, dns_check, unsubscribe)
from crm.opportunity_views import OpportunitiesViewSet
from crm.workspace_views import WorkspaceViewSet
router = DefaultRouter()
router.register('workspace',WorkspaceViewSet,basename='workspace')
router.register('opportunities',OpportunitiesViewSet,basename='opportunity')
router.register('email-accounts',AccountViewSet,basename='email-account')
router.register('messages',MessageViewSet,basename='message')
router.register('replies',ReplyViewSet,basename='reply')
router.register('conversations',ConversationViewSet,basename='conversation')
router.register('suppressions',SuppressionViewSet,basename='suppression')
router.register('notifications',NotificationViewSet,basename='notification')
router.register('email-drafts', DraftViewSet, basename='email-draft')
router.register('email-templates', TemplateViewSet, basename='email-template')
router.register('discovery', DiscoveryViewSet, basename='discovery')
router.register('campaigns', CampaignViewSet, basename='campaign')
for prefix, view, basename in [('companies', CompanyViewSet, 'company'), ('contacts', ContactViewSet, 'contact'),
    ('evidence', EvidenceViewSet, 'evidence'), ('signals', SignalViewSet, 'signal'), ('leads', LeadViewSet, 'lead'), ('audit-events', AuditViewSet, 'audit')]:
    router.register(prefix, view, basename=basename)
urlpatterns = [path('api/v1/delivery-settings/',delivery_settings), path('api/v1/contacts/<uuid:pk>/verify-email/',verify_contact), path('api/v1/deliverability/check/',dns_check), path('api/v1/unsubscribe/<str:token>/',unsubscribe), path('admin/', admin.site.urls), path('api/v1/discovery-schedule/', discovery_schedule), path('api/v1/', include(router.urls)),
    path('api/v1/auth/csrf/', CsrfView.as_view()), path('api/v1/auth/login/', LoginView.as_view()),
    path('api/v1/auth/logout/', LogoutView.as_view()), path('api/v1/auth/me/', MeView.as_view()),
    path('api/v1/dashboard/', dashboard), path('api/v1/health/live/', liveness), path('api/v1/health/ready/', readiness),
    path('api/v1/schema/', schema_view), path('api/v1/docs/', documentation)]
