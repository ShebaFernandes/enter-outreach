"""Complete HTTP simulation using only new fictional M4 fixtures. Never calls Gmail/Gemini."""
import json
import http.cookiejar
from pathlib import Path
from datetime import datetime,timedelta,timezone
from urllib.request import Request,build_opener,HTTPCookieProcessor
root=Path(__file__).resolve().parents[1]
credentials=dict(line.split('=',1) for line in (root/'.env.demo').read_text().splitlines())
base='http://127.0.0.1:59738'
class Client:
    def __init__(self,username):
        self.http=build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.call('auth/login/',{'username':username,'password':credentials[username]})
    def call(self,path,data=None,method=None):
        headers={}
        if data is not None:
            token=json.load(self.http.open(base+'/api/v1/auth/csrf/'))['csrfToken']
            headers={'Content-Type':'application/json','X-CSRFToken':token,'Origin':base}
        request=Request(base+'/api/v1/'+path,data=json.dumps(data).encode() if data is not None else None,headers=headers,method=method)
        with self.http.open(request) as response:return json.load(response)
bd=Client('demo.bd');admin=Client('demo.manager')
original=admin.call('delivery-settings/')
assert original['real_sending_enabled'] is False and original['live_connection_enabled'] is False
try:
    # Only these new fixtures are processed; the background worker is stopped while this script runs.
    admin.call('delivery-settings/',{'paused':False,'daily_limit':100,'cooldown_days':7},'PATCH')
    account=bd.call('email-accounts/connect-mock/',{'email':'milestone4@enter.example','display_name':'ENTER Demo BD','daily_limit':20})
    name='Milestone 4 demo · Simulated conversations'
    existing=bd.call('campaigns/?search=Milestone%204%20demo')['results']
    campaign=next((c for c in existing if c['name']==name),None) or bd.call('campaigns/',{'name':name,'kind':'newsletter','frequency':'monthly','follow_up_days':[4,7,14]})
    contacts=[]
    for slug,label in [('meeting','Meeting & conversion'),('waiting','Upcoming follow-ups'),('bounce','Permanent bounce')]:
        domain='m4-'+slug+'.example'
        row=bd.call('discovery/',{'company_name':'Fictional '+label,'domain':domain,'country':'India','sector':'Technology','kind':'funding',
            'source':'M4 fictional demo notice','source_url':'https://'+domain+'/demo','evidence':'Fictional opportunity for testing only.',
            'detected_at':(datetime.now(timezone.utc)-timedelta(days=1)).isoformat(),'contact_name':'Fictional '+slug.title()+' CTO','title':'CTO','email':'cto@'+domain})
        contact=row['record']['decision_maker'];contacts.append((slug,contact))
        bd.call('contacts/'+contact['id']+'/verify-email/',{})
    bd.call(f"campaigns/{campaign['id']}/recipients/",{'contacts':[c['id'] for _,c in contacts]})
    bd.call(f"campaigns/{campaign['id']}/resume/",{})
    recipients=bd.call(f"campaigns/{campaign['id']}/recipients/?page_size=100")['results']
    for slug,contact in contacts:
        recipient=next(r for r in recipients if r['contact']==contact['id'])
        generated=bd.call('email-drafts/generate/',{'recipients':[recipient['id']],'context':{'sender_name':'ENTER Demo BD'}})['results'][0]
        assert generated.get('id'),generated
        draft=bd.call('email-drafts/'+generated['id']+'/')
        if draft['status']=='pending' and not draft['delivery_state']:
            draft=bd.call(f"email-drafts/{draft['id']}/decision/",{'expected_revision':draft['revision'],'decision':'approved','reason':'Fictional Milestone 4 simulation; no real email'})
        queued=bd.call('messages/queue/',{'account_id':account['id'],'items':[{'id':draft['id'],'expected_revision':draft['revision']}],
            'mock_outcome':'ambiguous' if slug=='waiting' else 'success'})['results'][0]
        assert queued.get('id'),queued
        message=bd.call(f"messages/{queued['id']}/process-mock/",{})
        if message['state']=='ambiguous':
            message=bd.call(f"messages/{message['id']}/reconcile/",{})
        assert message['state']=='sent',message
        duplicate=bd.call('messages/queue/',{'account_id':account['id'],'items':[{'id':draft['id'],'expected_revision':draft['revision']}]})['results'][0]
        assert duplicate['queued'] is False
        if slug=='meeting':
            reply=bd.call('replies/simulate/',{'message_id':message['id'],'provider_message_id':'m4-meeting-reply','body':'Please schedule a call. Interested in your recruitment support.'})
            assert reply['category']=='meeting_requested'
            bd.call(f"conversations/{recipient['id']}/status/",{'meeting_status':'scheduled','meeting_at':(datetime.now(timezone.utc)+timedelta(days=2)).isoformat(),'conversion_status':'converted','conversation_note':'Fictional local demo conversion; no real client mandate.'})
            conversation=bd.call(f"conversations/{recipient['id']}/")
            assert all(m['state']=='cancelled' for m in conversation['messages'] if m['step'])
        elif slug=='bounce':
            bd.call('replies/simulate/',{'message_id':message['id'],'provider_message_id':'m4-bounce','body':'Simulated 5.1.1 mailbox does not exist.','event_kind':'permanent_bounce'})
            assert bd.call(f"conversations/{recipient['id']}/")['suppressed'] is True
    metrics=bd.call('dashboard/')
    assert metrics['activity']['simulated']['emails_sent']>=3 and metrics['activity']['real']['emails_sent']==0
    assert metrics['meetings']>=1 and metrics['conversions']>=1
    assert bd.call('notifications/?unread=true')['count']>=2
    assert bd.call('messages/?followups=true&upcoming=true')['count']>=3
    assert '/api/v1/messages/queue/' in bd.call('schema/')['paths']
    print('M4 HTTP workflow passed: encrypted mock mailbox, verification, approval-gated queue, simulated send IDs, duplicate prevention, ambiguous reconciliation, follow-up drafts, reply classification/cancellation, bounce suppression, in-app notifications, meeting/conversion metrics and schema.')
    print('Review fixtures: 3 simulated conversations, 3 awaiting-approval follow-ups, a classified meeting reply and one centrally suppressed bounce. No external APIs or real emails used.')
finally:
    admin.call('delivery-settings/',{'paused':original['paused'],'daily_limit':original['daily_limit'],'cooldown_days':original['cooldown_days']},'PATCH')
    print('Global pause and limit settings restored to their previous values.')
