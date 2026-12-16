"""HTTP verification of the local M2 demo; never prints credentials or sends mail."""
import json
import http.cookiejar
from pathlib import Path
from urllib.request import build_opener, HTTPCookieProcessor, Request
root=Path(__file__).resolve().parents[1]
credentials=dict(line.split('=',1) for line in (root/'.env.demo').read_text().splitlines())
client=build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))
base='http://127.0.0.1:59738'
def call(path,data=None,method=None):
    headers={}
    if data is not None:
        token=json.load(client.open(base+'/api/v1/auth/csrf/'))['csrfToken']
        headers={'Content-Type':'application/json','X-CSRFToken':token,'Origin':base}
    req=Request(base+'/api/v1/'+path,data=json.dumps(data).encode() if data is not None else None,headers=headers,method=method)
    with client.open(req) as response:return json.load(response)
call('auth/login/',{'username':'demo.bd','password':credentials['demo.bd']})
first=call('discovery/run/',{})
second=call('discovery/run/',{})
assert second['signals_created']==0 and second['duplicates']==7
funding=call('discovery/?kind=funding')['results']
assert funding
campaigns=call('campaigns/?search=Milestone%202%20demo')['results']
campaign=next((c for c in campaigns if c['name']=='Milestone 2 demo · Funding'),None)
if campaign is None:
    campaign=call('campaigns/',{'name':'Milestone 2 demo · Funding','kind':'funding','follow_up_days':[4,7,14]})
base_campaign=f"campaigns/{campaign['id']}/"
eligible=call(base_campaign+'eligible-contacts/')['results']
assert eligible
recipient=eligible[0]
call(base_campaign+'recipients/',{'contacts':[recipient['id']]})
repeat=call(base_campaign+'recipients/',{'contacts':[recipient['id']]})
assert repeat['added']==0
assert call(base_campaign+'resume/',{})['status']=='active'
assert call(base_campaign+'pause/',{})['status']=='paused'
assert call(base_campaign+'recipients/')['count']>=1
schema=call('schema/')
assert '/api/v1/discovery/' in schema['paths'] and '/api/v1/campaigns/' in schema['paths']
assert call('health/ready/')['status']=='ready'
assert call('dashboard/')['sending_enabled'] is False
print('M2 HTTP smoke passed through React proxy: CSRF/session, mock discovery, repeat-run dedupe, trigger filter, campaign create, matching recipients, duplicate skip, activation/pause, schema and readiness.')
print('Review data: seven mock discovery records and one paused funding demo campaign. No email send route or network provider calls used.')
