from django.db import IntegrityError
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework.views import exception_handler
from rest_framework.response import Response

def api_exception_handler(exc, context):
    if isinstance(exc, IntegrityError):
        return Response({'detail': 'Conflicting record or database constraint. Refresh and check for duplicates.'}, status=409)
    if isinstance(exc, DjangoValidationError):
        return Response(getattr(exc, 'message_dict', None) or {'detail': exc.messages}, status=400)
    return exception_handler(exc, context)
