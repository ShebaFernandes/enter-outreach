from django.contrib.auth import authenticate, login, logout
from django.middleware.csrf import get_token
from django.views.decorators.csrf import csrf_protect
from django.utils.decorators import method_decorator
from rest_framework.views import APIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework import serializers
from rest_framework.throttling import AnonRateThrottle
from crm.services import audit

class LoginThrottle(AnonRateThrottle):
    scope = 'login'
class LoginInput(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    password = serializers.CharField(max_length=1024, trim_whitespace=False, write_only=True)
def user_data(user):
    return {'id': user.pk, 'username': user.username, 'role': user.role, 'is_administrator': user.is_administrator}
class CsrfView(APIView):
    permission_classes = [AllowAny]
    def get(self, request):
        return Response({'csrfToken': get_token(request)})
@method_decorator(csrf_protect, name='dispatch')
class LoginView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [LoginThrottle]
    def post(self, request):
        data = LoginInput(data=request.data)
        data.is_valid(raise_exception=True)
        user = authenticate(request, **data.validated_data)
        if not user:
            return Response({'detail': 'Invalid credentials.'}, status=400)
        login(request, user)
        audit(user, 'login', user)
        return Response(user_data(user))
class LogoutView(APIView):
    def post(self, request):
        audit(request.user, 'logout', request.user)
        logout(request)
        return Response(status=204)
class MeView(APIView):
    def get(self, request):
        return Response(user_data(request.user))
