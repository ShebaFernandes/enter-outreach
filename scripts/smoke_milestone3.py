"""Exercise local Email Studio via its React proxy. No emails or external APIs."""
import json
import http.cookiejar
from pathlib import Path
from urllib.request import Request, build_opener, HTTPCookieProcessor
root=Path(__file__).resolve().parents[1]
credentials=dict(line.split('=',1) for line in (root/'.env.demo').read_text().splitlines())
client=build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))
base='http://127.0.0.1:59738'
def call(path,data=None,method=None):
    headers={}
    if data is not None:
        token=json.load(client.open(base+'/api/v1/auth/csrf/'))['csrfToken']
        headers={'Content-Type':'application/json','X-CSRFToken':token,'Origin':base}
    request=Request(base+'/api/v1/'+path,data=json.dumps(data).encode() if data is not None else None,headers=headers,method=method)
    with client.open(request) as response:return json.load(response)
call('auth/login/',{'username':'demo.bd','password':credentials['demo.bd']})
known=call('email-templates/?page_size=100')['results']
fixtures=[{'name':'ENTER · Recruitment introduction','kind':'outreach','subject':'Recruitment support for {{company_name}}','body_html':'<p>Hi {{first_name}},</p><p>I’m {{sender_name}} from ENTER Recruitment. Are there any hiring requirements at {{company_name}} where we could help?</p><p>Regards,<br>{{sender_name}}</p>','cta_label':'Explore recruitment support','cta_url':'https://enter.example/contact'},
 {'name':'ENTER · Monthly newsletter','kind':'newsletter','subject':'A recruitment update for {{company_name}}','body_html':'<h1>ENTER Recruitment</h1><h2>Let’s discuss your hiring priorities</h2><p>Hi {{first_name}},</p><p>We would welcome a conversation about current or upcoming hiring requirements at {{company_name}}.</p><p>{{sender_name}}<br>ENTER Recruitment</p>','cta_label':'Talk to ENTER','cta_url':'https://enter.example/contact'}]
for fixture in fixtures:
    if not any(t['name']==fixture['name'] for t in known):call('email-templates/',fixture)
assert 'first_name' in call('email-templates/variables/')['variables']
layout=call('email-templates/preview/',fixtures[1])
assert 'ENTER Recruitment' in layout['preview_html']
campaign_name='Milestone 3 demo · Email Studio'
known_campaigns=call('campaigns/?search=Milestone%203%20demo')['results']
campaign=next((c for c in known_campaigns if c['name']==campaign_name),None)
if not campaign:campaign=call('campaigns/',{'name':campaign_name,'kind':'newsletter','frequency':'monthly','follow_up_days':[4,7,14]})
contacts=call(f"campaigns/{campaign['id']}/eligible-contacts/?search=orbit")['results']
if not contacts:contacts=call(f"campaigns/{campaign['id']}/eligible-contacts/")['results']
assert contacts
call(f"campaigns/{campaign['id']}/recipients/",{'contacts':[contacts[0]['id']]})
recipient=call(f"campaigns/{campaign['id']}/recipients/")['results'][0]
preview=call('email-drafts/preview/',{'recipient_id':recipient['id'],'context':{'sender_name':'ENTER Demo BD'}})
assert preview['body_html'] and 'img-src data:' in preview['preview_html']
generated=call('email-drafts/generate/',{'recipients':[recipient['id']],'context':{'sender_name':'ENTER Demo BD'}})['results'][0]
assert generated.get('id')
draft=call('email-drafts/'+generated['id']+'/')
assert call('email-drafts/generate/',{'recipients':[recipient['id']]})['results'][0]['created'] is False
if generated['created']:
    approved=call(f"email-drafts/{draft['id']}/decision/",{'expected_revision':draft['revision'],'decision':'approved','reason':'Local mock workflow check; no sending'})
    assert approved['status']=='approved'
    revised=call(f"email-drafts/{draft['id']}/",{'expected_revision':approved['revision'],'subject':'A conversation about your hiring priorities'},method='PATCH')
    assert revised['status']=='pending' and revised['revision']==2 and len(revised['approvals'])==1
assert call('dashboard/')['sending_enabled'] is False
assert call('health/ready/')['status']=='ready'
assert '/api/v1/email-drafts/' in call('schema/')['paths']
print('M3 HTTP smoke passed: session/CSRF, reusable templates/newsletter, layout and recipient previews, contextual mock draft, duplicate skip, exact-revision approval, edit invalidation/history, schema and readiness.')
print('Review fixtures: two templates and a pending mock draft in Milestone 3 demo · Email Studio. All CTA links use fictional enter.example; no emails or external AI calls.')
