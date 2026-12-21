"""Exercise real HTTP login and dashboard without printing credentials or cookies."""
import json, http.cookiejar
from urllib.request import build_opener, HTTPCookieProcessor, Request
from pathlib import Path
root=Path(__file__).resolve().parents[1]
password=dict(line.split('=',1) for line in (root/'.env.demo').read_text().splitlines())['demo.bd']
base='http://127.0.0.1:59738'
client=build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))
def call(path, data=None):
    headers={}
    if data is not None:
        token=json.load(client.open(base+'/api/v1/auth/csrf/'))['csrfToken']
        headers={'Content-Type':'application/json','X-CSRFToken':token,'Origin':base}
    req=Request(base+'/api/v1/'+path,data=json.dumps(data).encode() if data is not None else None,headers=headers)
    from urllib.error import HTTPError
    try:
        response=client.open(req)
    except HTTPError as exc:
        print('HTTP failure:',exc.code,exc.read().decode()[:1500]);raise
    with response:
        return response.status,json.load(response)
assert call('auth/login/',{'username':'demo.bd','password':password})[0]==200
assert call('auth/me/')[1]['username']=='demo.bd'
metrics=call('dashboard/')[1]
assert metrics['leads']>=6 and metrics['sending_enabled'] is False
page=call('leads/')[1]
assert page['count']>=6
assert call('schema/')[1]['openapi']=='3.0.3'
print('HTTP smoke passed: CSRF + session login, current user, dashboard, leads and OpenAPI via React proxy.')
