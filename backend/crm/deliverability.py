"""Offline TXT-record checks. This never queries or changes ENTER DNS."""
import base64
import re

def check_records(spf,dkim,dmarc):
    spf=spf.strip();dkim=dkim.strip();dmarc=dmarc.strip()
    policies=dict((key.strip().lower(),value.strip()) for key,value in re.findall(r'([A-Za-z]+)\s*=\s*([^;]*)',dmarc))
    dkim_parts=dict((key.strip().lower(),value.strip()) for key,value in re.findall(r'([A-Za-z]+)\s*=\s*([^;]*)',dkim))
    try:key_ok=len(base64.b64decode(dkim_parts.get('p',''),validate=True))>=32
    except Exception:key_ok=False
    return {'mode':'offline_supplied_records','dns_queried':False,'checks':[
        {'name':'SPF','ok':spf.startswith('v=spf1 ') and bool(re.search(r'(^|\s)[~\-?+]all$',spf)),'detail':'Checks v=spf1 syntax and terminal all mechanism; DNS includes/lookup limits are not resolved.'},
        {'name':'DKIM','ok':dkim_parts.get('v','DKIM1')=='DKIM1' and key_ok,'detail':'Checks for a nonempty base64 public key; does not validate signatures, key strength or alignment.'},
        {'name':'DMARC','ok':policies.get('v')=='DMARC1' and policies.get('p') in ['none','quarantine','reject'],'detail':'Checks version and policy. Monitoring/report delivery and SPF/DKIM alignment still need live validation.'}]}
