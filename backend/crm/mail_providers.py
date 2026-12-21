"""Mock Gmail by default. Real OAuth/Gmail adapters are gated and never auto-enabled."""
import base64
import json
import secrets
import time
import hmac
from datetime import datetime, timezone as dt_timezone
from django.utils import timezone
from email import policy
from email.parser import BytesParser
from email.utils import parseaddr
from urllib.parse import quote
from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from rest_framework.exceptions import ValidationError, PermissionDenied
from .models import EmailAccount, OutboundMessage

GMAIL_SCOPES=['https://www.googleapis.com/auth/gmail.send','https://www.googleapis.com/auth/gmail.readonly']
class TransientSendError(Exception):pass
class AmbiguousSendError(Exception):pass
class PermanentSendError(Exception):pass

def encrypt_tokens(value):
    if not settings.OUTREACH_TOKEN_ENCRYPTION_KEY:raise ValidationError('Configure the private token encryption key before connecting accounts.')
    try:return Fernet(settings.OUTREACH_TOKEN_ENCRYPTION_KEY.encode()).encrypt(json.dumps(value).encode()).decode()
    except (ValueError,TypeError):raise ValidationError('Token encryption is not configured correctly.')

def decrypt_tokens(value):
    try:return json.loads(Fernet(settings.OUTREACH_TOKEN_ENCRYPTION_KEY.encode()).decrypt(value.encode()))
    except (InvalidToken,ValueError,TypeError,AttributeError):raise ValidationError('Stored credentials cannot be decrypted. Reconnect the account after fixing the key.')

def require_live_connection():
    if not settings.GMAIL_LIVE_CONNECTION_APPROVED:raise PermissionDenied('Live Gmail connection is not approved. Use a mock account.')

def oauth_flow(**kwargs):
    require_live_connection()
    if not settings.GOOGLE_OAUTH_CLIENT_ID or not settings.GOOGLE_OAUTH_CLIENT_SECRET or not settings.ENTER_ALLOWED_EMAIL_DOMAINS:
        raise ValidationError('Live OAuth requires client settings and an explicit ENTER domain allowlist.')
    from google_auth_oauthlib.flow import Flow
    config={'web':{'client_id':settings.GOOGLE_OAUTH_CLIENT_ID,'client_secret':settings.GOOGLE_OAUTH_CLIENT_SECRET,
        'auth_uri':'https://accounts.google.com/o/oauth2/auth','token_uri':'https://oauth2.googleapis.com/token',
        'redirect_uris':[settings.GOOGLE_OAUTH_REDIRECT_URI]}}
    return Flow.from_client_config(config,scopes=GMAIL_SCOPES,redirect_uri=settings.GOOGLE_OAUTH_REDIRECT_URI,**kwargs)

def begin_oauth(request):
    flow=oauth_flow(autogenerate_code_verifier=True)
    state=secrets.token_urlsafe(32)
    url,_=flow.authorization_url(state=state,access_type='offline',prompt='consent',include_granted_scopes='false',**({'login_hint':settings.OUTREACH_SENDER_EMAIL} if settings.OUTREACH_SENDER_EMAIL else {}))
    request.session['gmail_oauth']={'state':state,'owner':request.user.pk,'expires':time.time()+600,
        'verifier':encrypt_tokens({'value':flow.code_verifier})}
    return url

def complete_oauth(request):
    require_live_connection()
    pending=request.session.pop('gmail_oauth',None)
    state=request.query_params.get('state','')
    if not pending or pending['owner']!=request.user.pk or pending['expires']<time.time() or not hmac.compare_digest(pending['state'].encode(),state.encode()):
        raise ValidationError('OAuth request expired or state did not match. Start again.')
    code=request.query_params.get('code','')
    if not code or len(code)>4000:raise ValidationError('OAuth consent was not completed.')
    flow=oauth_flow(code_verifier=decrypt_tokens(pending['verifier'])['value'])
    try:
        flow.fetch_token(code=code,timeout=15)
        credentials=flow.credentials
        from google.auth.transport.requests import AuthorizedSession
        session=AuthorizedSession(credentials)
        response=session.get('https://gmail.googleapis.com/gmail/v1/users/me/profile',timeout=15)
        response.raise_for_status()
        email=response.json()['emailAddress'].strip().lower()
        from django.core.validators import validate_email
        validate_email(email)
    except Exception:raise ValidationError('Google OAuth/profile verification failed. No credentials were exposed; retry authorization.')
    if email.split('@')[-1] not in settings.ENTER_ALLOWED_EMAIL_DOMAINS:raise PermissionDenied('This Google account is not in the authorized ENTER domain allowlist.')
    granted=set(credentials.granted_scopes or credentials.scopes or [])
    if not set(GMAIL_SCOPES).issubset(granted):raise ValidationError('Google did not grant the required sending and reply-reading scopes.')
    existing=EmailAccount.objects.filter(email__iexact=email).first()
    if existing and existing.owner_id!=request.user.pk:raise PermissionDenied('This mailbox is already assigned to another user.')
    token_data=json.loads(credentials.to_json())
    if not token_data.get('refresh_token') and existing:
        token_data['refresh_token']=decrypt_tokens(existing.encrypted_tokens).get('refresh_token')
    if not token_data.get('refresh_token'):raise ValidationError('No refresh token was granted. Revoke/re-authorize with offline consent.')
    account,_=EmailAccount.objects.update_or_create(email=email,defaults={'owner':request.user,'display_name':request.user.get_full_name() or request.user.username,
        'provider':'gmail','connected':True,'encrypted_tokens':encrypt_tokens(token_data)})
    return account

class MockGmail:
    def send(self,message,mime):
        if not message.account.email.lower().endswith('.example') or not message.draft.recipient.email.lower().endswith('.example'):
            raise PermanentSendError('Mock Gmail accepts fictional .example addresses only.')
        receipt={'id':'mock-msg-'+str(message.pk),'threadId':'mock-thread-'+str(message.draft.recipient_id)}
        if message.mock_outcome=='transient_once' and message.attempts==1:raise TransientSendError('Simulated 429 rejection; message was not accepted.')
        if message.mock_outcome=='permanent_failure':raise PermanentSendError('Simulated provider rejection; message was not accepted.')
        OutboundMessage.objects.filter(pk=message.pk).update(mock_receipt=receipt)
        if message.mock_outcome=='ambiguous':raise AmbiguousSendError('Simulated acceptance followed by timeout. Reconcile; never blindly resend.')
        return receipt
    def reconcile(self,message):
        message.refresh_from_db(fields=['mock_receipt'])
        return message.mock_receipt or None
    def replies(self,account,recipient_id=None):return []

class RealGmail:
    def session(self,account):
        require_live_connection()
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import AuthorizedSession
        data=decrypt_tokens(account.encrypted_tokens)
        # Never trust a token URI read from a database record.
        data['token_uri']='https://oauth2.googleapis.com/token'
        return AuthorizedSession(Credentials.from_authorized_user_info(data,scopes=GMAIL_SCOPES))
    def store_refreshed(self,account,session):
        EmailAccount.objects.filter(pk=account.pk).update(encrypted_tokens=encrypt_tokens(json.loads(session.credentials.to_json())))
    def send(self,message,mime):
        if not settings.REAL_EMAIL_SENDING_APPROVED or not settings.EMAIL_SEND_ENABLED:
            raise PermanentSendError('Real sending is disabled.')
        session=self.session(message.account)
        payload={'raw':base64.urlsafe_b64encode(mime).decode()}
        if message.draft.in_reply_to_id:
            payload['threadId']=message.draft.in_reply_to.provider_thread_id
        elif message.draft.step:
            first=OutboundMessage.objects.filter(draft__recipient=message.draft.recipient,draft__step=0,draft__in_reply_to__isnull=True,state='sent').first()
            if first and first.provider_thread_id:payload['threadId']=first.provider_thread_id
        try:
            response=session.post('https://gmail.googleapis.com/gmail/v1/users/me/messages/send',json=payload,timeout=20,allow_redirects=False)
            self.store_refreshed(message.account,session)
        except Exception:raise AmbiguousSendError('Provider transport failed; delivery may have occurred. Reconciliation required.')
        if response.status_code==429:raise TransientSendError('Gmail rejected the request with a rate limit.')
        if response.status_code>=500:raise AmbiguousSendError('Gmail server result is uncertain. Reconciliation required.')
        if response.status_code not in [200,201]:raise PermanentSendError('Gmail rejected the request; check authorization and account status.')
        try:
            data=response.json()
            if not data.get('id') or not data.get('threadId'):raise ValueError()
            return {'id':data['id'],'threadId':data['threadId']}
        except Exception:raise AmbiguousSendError('Gmail accepted the request without a usable receipt. Reconciliation required.')
    def reconcile(self,message):
        session=self.session(message.account)
        response=session.get('https://gmail.googleapis.com/gmail/v1/users/me/messages',params={'q':'rfc822msgid:'+message.rfc_message_id,'labelIds':'SENT','maxResults':2},timeout=15)
        response.raise_for_status();data=response.json()
        self.store_refreshed(message.account,session)
        matches=data.get('messages',[])
        return {'id':matches[0]['id'],'threadId':matches[0]['threadId']} if len(matches)==1 else None
    def replies(self,account,recipient_id=None):
        session=self.session(account);events=[]
        threads=OutboundMessage.objects.filter(account=account,state='sent').exclude(provider_thread_id='').values('provider_thread_id').distinct().count()
        if threads>100:raise ValidationError('This pilot requires mailbox pagination beyond 100 application threads.')
        # Bounded polling of known application conversations, never a full-mailbox export.
        sent=OutboundMessage.objects.filter(account=account,state='sent').select_related('draft__recipient').order_by('provider_thread_id','-sent_at').distinct('provider_thread_id')
        if recipient_id:sent=sent.filter(draft__recipient_id=recipient_id)
        sent=sent[:100]
        seen=set()
        for message in sent:
            if not message.provider_thread_id or message.provider_thread_id in seen:continue
            seen.add(message.provider_thread_id)
            response=session.get('https://gmail.googleapis.com/gmail/v1/users/me/threads/'+quote(message.provider_thread_id,safe=''),params={'format':'metadata'},timeout=15)
            response.raise_for_status()
            for item in response.json().get('messages',[]):
                if 'SENT' in item.get('labelIds',[]):continue
                headers={h['name'].lower():h['value'] for h in item.get('payload',{}).get('headers',[])}
                sender=parseaddr(headers.get('from',''))[1].lower()
                if sender!=message.draft.recipient.email.lower():continue
                raw=session.get('https://gmail.googleapis.com/gmail/v1/users/me/messages/'+quote(item['id'],safe=''),params={'format':'raw'},timeout=15)
                raw.raise_for_status()
                encoded=raw.json().get('raw','')
                if len(encoded)>300_000:continue
                parsed=BytesParser(policy=policy.default).parsebytes(base64.urlsafe_b64decode(encoded+'='*(-len(encoded)%4)))
                textpart=parsed.get_body(preferencelist=('plain','html')) if parsed.is_multipart() else parsed
                body=textpart.get_content() if textpart and textpart.get_content_maintype()=='text' else '[No supported text reply; manual review required]'
                if textpart and textpart.get_content_type()=='text/html':
                    from .email_content import sanitize,plain_text
                    body=plain_text(sanitize(str(body)))
                events.append({'message_id':str(message.pk),'provider_message_id':item['id'],'provider_thread_id':message.provider_thread_id,
                    'rfc_message_id':str(parsed.get('Message-ID',''))[:250],'sender':sender,'body':str(body)[:10000],'automated':headers.get('auto-submitted','no').lower()!='no' or headers.get('precedence','').lower() in ['bulk','list','junk'],'event_kind':'reply','received_at':datetime.fromtimestamp(int(item.get('internalDate',str(int(time.time()*1000))))/1000,tz=dt_timezone.utc)})
        # A real DSN must identify both our stable Message-ID and final recipient.
        tracked_ids=list(OutboundMessage.objects.filter(account=account,state='sent').exclude(rfc_message_id='').order_by('-sent_at').values_list('rfc_message_id',flat=True)[:100])
        if not tracked_ids:
            self.store_refreshed(account,session);return events
        bounce_query='newer_than:30d (from:mailer-daemon OR from:postmaster) ('+' OR '.join('"'+value.strip('<>')+'"' for value in tracked_ids)+')'
        bounces=session.get('https://gmail.googleapis.com/gmail/v1/users/me/messages',params={'q':bounce_query,'maxResults':50},timeout=15)
        bounces.raise_for_status()
        for item in bounces.json().get('messages',[]):
            raw=session.get('https://gmail.googleapis.com/gmail/v1/users/me/messages/'+quote(item['id'],safe=''),params={'format':'raw'},timeout=15)
            raw.raise_for_status();encoded=raw.json().get('raw','')
            if len(encoded)>300_000:continue
            parsed=BytesParser(policy=policy.default).parsebytes(base64.urlsafe_b64decode(encoded+'='*(-len(encoded)%4)))
            embedded_ids=[part.get('Message-ID') for part in parsed.walk() if part is not parsed and part.get('Message-ID')]
            for part in parsed.walk():
                if part.get_content_type()=='text/rfc822-headers':
                    headers=BytesParser(policy=policy.default).parsebytes(part.get_payload(decode=True) or b'')
                    if headers.get('Message-ID'):embedded_ids.append(headers['Message-ID'])
            original=OutboundMessage.objects.filter(account=account,state='sent',rfc_message_id__in=embedded_ids).select_related('draft__recipient').first()
            if not original:continue
            for part in parsed.walk():
                if part.get_content_type()!='message/delivery-status':continue
                blocks=part.get_payload()
                for block in blocks if isinstance(blocks,list) else []:
                    recipient=str(block.get('Final-Recipient','')).split(';')[-1].strip().lower()
                    status=str(block.get('Status','')).strip()
                    if recipient!=original.draft.recipient.email.lower() or not status.startswith(('4.','5.')):continue
                    events.append({'message_id':str(original.pk),'provider_message_id':item['id'],'provider_thread_id':original.provider_thread_id,
                        'sender':parseaddr(parsed.get('From',''))[1] or original.draft.recipient.email,
                        'body':str(block.get('Diagnostic-Code','Delivery status '+status))[:10000],
                        'event_kind':'permanent_bounce' if status.startswith('5.') else 'temporary_bounce'})
        self.store_refreshed(account,session)
        return events

def gmail_provider(account):
    if account.provider=='mock':return MockGmail()
    if account.provider=='gmail':require_live_connection();return RealGmail()
    raise ValidationError('Unknown email account provider.')

class MockEmailVerifier:
    def verify(self,email):
        return {'status':'mock_verified' if email.lower().endswith('.example') else 'unknown',
                'provider':'mock','reason':'Simulated syntax/domain check only; no mailbox was contacted.'}
class RealEmailVerifier:
    def verify(self,email):raise ValidationError('No real verification provider has been selected or approved.')
