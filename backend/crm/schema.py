"""Serve the checked-in OpenAPI contract without a remote CDN dependency."""
import json
from pathlib import Path
from django.http import JsonResponse, HttpResponse
from django.contrib.auth.decorators import login_required

@login_required(login_url='/admin/login/')
def schema_view(request):
    return JsonResponse(json.loads((Path(__file__).resolve().parents[2] / 'docs/openapi.json').read_text()))

@login_required(login_url='/admin/login/')
def documentation(request):
    return HttpResponse('''<!doctype html><html lang="en"><meta charset="utf-8"><title>ENTER Outreach API</title>
<style>body{font:14px system-ui;max-width:1000px;margin:30px auto}pre{white-space:pre-wrap}article{border-top:1px solid #ddd;padding:12px}code{font-size:13px}</style>
<h1>ENTER Outreach API v1</h1><p>Session authentication. POST/PUT/PATCH require the X-CSRFToken header.
<a href="../schema/">Download OpenAPI JSON</a>. Login through the API or Django Admin.</p><main></main>
<script>fetch('../schema/').then(r=>r.json()).then(s=>{for(const [p,ms] of Object.entries(s.paths))for(const [m,o] of Object.entries(ms)){const a=document.createElement('article');const h=document.createElement('h3');h.textContent=m.toUpperCase()+' '+p;a.append(h);const pre=document.createElement('pre');pre.textContent=JSON.stringify(o,null,2);a.append(pre);document.querySelector('main').append(a)}})</script></html>''')
