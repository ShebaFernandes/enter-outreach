"""Retired one-off self-test. Historical implementation retained below for audit."""
raise SystemExit("Retired: restricted sending bypass is disabled. Use isolated mock-provider tests and the normal workspace sending flow.")
import os,sys,uuid,base64
from email.message import EmailMessage
from email.utils import format_datetime
sys.path.insert(0,'backend');os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings')
import django
django.setup()
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from crm.models import Company,Contact,Campaign,CampaignRecipient,EmailDraft,EmailApproval,EmailAccount,OutboundMessage,Suppression,DeliverySettings
from crm.delivery import content_hash,build_context
from crm.mail_providers import RealGmail
from crm.services import audit
SENDER='sheba@enterrecruitment.com'
RECIPIENT='shebafernandes5@gmail.com'
SUBJECT='ENTER Outreach — Inbox Test'
BODY='Hi Sheba,\n\nThis is a test email from ENTER Outreach to check how sent emails and replies appear in the Inbox.\n\nPlease reply: “Received—Inbox test successful.”\n\nRegards,\nSheba\nENTER Recruitment'
if sys.argv[1:] != ['--approved-one-test']:raise SystemExit('Explicit one-test approval argument required.')
assert not settings.EMAIL_SEND_ENABLED and not settings.REAL_EMAIL_SENDING_APPROVED
assert DeliverySettings.objects.get(pk=1).paused
account=EmailAccount.objects.select_related('owner').get(email=SENDER,provider='gmail',connected=True)
actor=account.owner
assert actor.is_active and settings.OUTREACH_SENDER_EMAIL==SENDER
assert not Suppression.objects.filter(email__iexact=RECIPIENT).exists()
provider=RealGmail();session=provider.session(account)
# Never replay a send following an authentication failure.
session._max_refresh_attempts=0
profile=session.get('https://gmail.googleapis.com/gmail/v1/users/me/profile',timeout=15)
profile.raise_for_status();assert profile.json()['emailAddress'].lower()==SENDER
provider.store_refreshed(account,session)
with transaction.atomic():
 DeliverySettings.objects.select_for_update().get(pk=1)
 if OutboundMessage.objects.filter(draft__recipient__campaign__name='ENTER authorised Inbox self-test').exists():raise SystemExit('Test already recorded. No resend; inspect its delivery state.')
 company,_=Company.objects.get_or_create(domain='inbox-test.enter.example',defaults={'name':'ENTER Inbox Test','owner':actor})
 contact,_=Contact.objects.get_or_create(company=company,email=RECIPIENT,defaults={'name':'Sheba Fernandes','source':'User-authorised personal test mailbox'})
 campaign=Campaign.objects.create(owner=actor,name='ENTER authorised Inbox self-test',kind='newsletter',frequency='once',status='paused',follow_up_days=[])
 recipient=CampaignRecipient.objects.create(campaign=campaign,contact=contact,email=RECIPIENT)
 content={'subject':SUBJECT,'body_html':'<p>'+BODY.replace('\n\n','</p><p>').replace('\n','<br>')+'</p>','cta_label':'','cta_url':''}
 draft=EmailDraft.objects.create(recipient=recipient,**content,status='approved',provider='manual',context_snapshot=build_context(recipient,actor,{'sender_name':'Sheba'}))
 snapshot={**content,'recipient_email':RECIPIENT}
 EmailApproval.objects.create(draft=draft,actor=actor,revision=1,decision='approved',reason='User explicitly approved one self-test only. No other recipients or follow-ups.',content_snapshot=snapshot)
 mid=uuid.uuid4();rfc=f'<{mid}@enterrecruitment.com>'
 message=OutboundMessage.objects.create(id=mid,draft=draft,account=account,requested_by=actor,state='sending',simulated=False,attempts=1,claimed_at=timezone.now(),approved_revision=1,approved_content=snapshot,content_hash=content_hash(snapshot),rfc_message_id=rfc,attempt_log=[{'at':timezone.now().isoformat(),'attempt':1,'outcome':'authorised_single_self_test'}])
 audit(actor,'authorised_inbox_self_test',message,{'recipient':RECIPIENT,'no_followups':True})
email=EmailMessage();email['From']=SENDER;email['To']=RECIPIENT;email['Subject']=SUBJECT;email['Message-ID']=rfc;email['Date']=format_datetime(timezone.now());email.set_content(BODY)
try:
 response=session.post('https://gmail.googleapis.com/gmail/v1/users/me/messages/send',json={'raw':base64.urlsafe_b64encode(email.as_bytes()).decode()},timeout=20,allow_redirects=False)
 if response.status_code not in (200,201):raise RuntimeError('Gmail HTTP '+str(response.status_code))
 receipt=response.json()
 if not receipt.get('id') or not receipt.get('threadId'):raise RuntimeError('Missing Gmail receipt')
 message.state='sent';message.sent_at=timezone.now();message.provider_message_id=receipt['id'];message.provider_thread_id=receipt['threadId'];message.save()
 provider.store_refreshed(account,session)
 audit(actor,'email_sent',message,{'single_authorised_test':True})
 print({'state':'sent','conversation_id':str(recipient.pk),'message_id':str(message.pk),'followups':0})
except Exception as exc:
 message.state='ambiguous';message.last_error='Single test result uncertain; no retry. '+type(exc).__name__;message.save()
 print({'state':'ambiguous','error_type':type(exc).__name__,'no_retry':True})
finally:
 session.close()
 assert DeliverySettings.objects.get(pk=1).paused
 assert not settings.EMAIL_SEND_ENABLED and not settings.REAL_EMAIL_SENDING_APPROVED
 print('Sending OFF; global pause ON. Normal queue was never enabled.')
