"""Restricted mail merge, HTML sanitization and a fixed ENTER email frame."""
import base64
import re
from html import escape
from html.parser import HTMLParser
from urllib.parse import urlsplit
import nh3
from rest_framework.exceptions import ValidationError

VARIABLES = ['first_name','last_name','company_name','designation','hiring_requirement','business_trigger','previous_interaction','sender_name']
TOKEN = re.compile(r'{{\s*([a-z_]+)\s*}}')

def safe_url(value, blank=True):
    value = (value or '').strip()
    if not value and blank:
        return ''
    try:
        parsed = urlsplit(value)
    except ValueError:
        raise ValidationError('Enter a valid absolute http(s) URL.')
    if parsed.scheme not in ['http','https'] or not parsed.hostname or parsed.username or parsed.password or any(c in value for c in ['\n','\r','\t']):
        raise ValidationError('Use an absolute http(s) URL without embedded credentials.')
    return value

def filter_attribute(tag, attribute, value):
    if attribute in ['href','src']:
        try:
            return safe_url(value, blank=False)
        except (ValidationError, ValueError):
            return None
    return value

def sanitize(value):
    return nh3.clean(value, tags={'p','br','div','span','h1','h2','h3','strong','b','em','i','u','ul','ol','li','blockquote','a','img','hr'},
        attributes={'a':{'href','title'},'img':{'src','alt','width','height'}},
        url_schemes={'http','https'}, attribute_filter=filter_attribute,
        clean_content_tags={'script','style','iframe','object','svg','math','template'}, strip_comments=True)

def check_variables(value):
    names=TOKEN.findall(value)
    unknown=set(names)-set(VARIABLES)
    remainder=TOKEN.sub('',value)
    if unknown or '{{' in remainder or '}}' in remainder or '{%' in value:
        raise ValidationError('Use only supported {{variable_name}} merge fields: '+', '.join(VARIABLES))

class MergePositionValidator(HTMLParser):
    def handle_starttag(self,tag,attrs):
        for _,value in attrs:
            if value and ('{{' in value or '}}' in value):
                raise ValidationError('Merge fields belong in text, not HTML attributes or image/link URLs.')
    handle_startendtag=handle_starttag

def validate_content(subject, body, cta_label='', cta_url='', template=False):
    if not subject.strip() or len(subject)>250 or '\n' in subject or '\r' in subject:
        raise ValidationError({'subject':'Enter a single-line subject of 1–250 characters.'})
    if len(body)>50000:
        raise ValidationError({'body_html':'Email HTML limit is 50,000 characters.'})
    if len(cta_label)>100:
        raise ValidationError({'cta_label':'CTA label limit is 100 characters.'})
    safe_url(cta_url)
    if '{{' in cta_url or '}}' in cta_url:
        raise ValidationError('CTA destinations must be fixed URLs, without merge fields.')
    if bool(cta_label.strip()) != bool(cta_url.strip()):
        raise ValidationError('Provide both CTA text and destination, or leave both blank.')
    if template:
        parser=MergePositionValidator();parser.feed(body)
    body=sanitize(body)
    text=plain_text(body).strip()
    if not text and '<img' not in body:
        raise ValidationError({'body_html':'Email content cannot be empty.'})
    for content in [subject,body,cta_label]:
        check_variables(content)
        if not template and TOKEN.search(content):
            raise ValidationError('Resolve every merge field before approval.')
    if template:
        parser=MergePositionValidator();parser.feed(body)
    return body

def merge(subject,body,context,cta_label='',cta_url=''):
    validate_content(subject,body,cta_label,cta_url,template=True)
    def replace(value,html=False):
        return TOKEN.sub(lambda match: escape(str(context.get(match[1],'')),quote=True) if html else str(context.get(match[1],'')),value)
    subject=replace(subject).replace('\r',' ').replace('\n',' ')
    result={'subject':subject,'body_html':sanitize(replace(body,True)), 'cta_label':replace(cta_label),'cta_url':cta_url}
    result['body_html']=validate_content(**{'subject':result['subject'],'body':result['body_html'],'cta_label':result['cta_label'],'cta_url':result['cta_url']})
    return result

class TextExtractor(HTMLParser):
    def __init__(self):super().__init__();self.parts=[]
    def handle_data(self,data):self.parts.append(data)
    def handle_endtag(self,tag):
        if tag in ['p','div','li','h1','h2','h3']:self.parts.append('\n')
def plain_text(value):
    parser=TextExtractor();parser.feed(value);return ''.join(parser.parts)

LOGO_SVG='<svg xmlns="http://www.w3.org/2000/svg" width="150" height="48"><rect width="150" height="48" fill="white"/><text x="0" y="29" font-family="Arial,sans-serif" font-weight="900" font-size="32" letter-spacing="-2">ENTER</text><text x="1" y="44" font-family="Arial,sans-serif" font-size="8" letter-spacing="3">RECRUITMENT</text></svg>'
LOGO_URL='data:image/svg+xml;base64,'+base64.b64encode(LOGO_SVG.encode()).decode()
def render_email(subject,body_html,cta_label='',cta_url=''):
    body_html=sanitize(body_html)
    cta=''
    if cta_label and cta_url:
        safe_url(cta_url)
        cta=f'<p><a href="{escape(cta_url,quote=True)}" style="display:inline-block;background:#191b20;color:#fff;padding:11px 18px;border-radius:4px;text-decoration:none">{escape(cta_label)}</a></p>'
    return f'''<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"><title>{escape(subject)}</title><style>body{{margin:0;background:#f4f5f6;font:14px/1.65 Arial,sans-serif;color:#292d34}}main{{max-width:580px;margin:20px auto;background:white;border:1px solid #e3e5e8;padding:30px}}h1{{font-size:25px}}h2{{font-size:20px}}h3{{font-size:16px}}img{{max-width:100%;height:auto}}a{{color:#273c54}}footer{{margin-top:30px;border-top:1px solid #eee;padding-top:15px;font-size:10px;color:#8b929c}}</style></head><body><main><img src="{LOGO_URL}" alt="ENTER Recruitment" width="150" height="48"><hr style="border:0;border-top:1px solid #eee;margin:20px 0">{body_html}{cta}<footer>ENTER Recruitment · Local email preview · Sending disabled</footer></main></body></html>'''
