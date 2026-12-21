from pathlib import Path
from django.conf import settings
from django.http import FileResponse,HttpResponseNotFound
from django.urls import path
from .urls import urlpatterns as api_patterns

def app(request):
    index=Path(settings.WHITENOISE_ROOT)/'index.html'
    if not index.is_file():return HttpResponseNotFound('App build unavailable')
    response=FileResponse(index.open('rb'),content_type='text/html')
    response['Cache-Control']='no-store'
    return response

urlpatterns=[*api_patterns,path('',app)]
