from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import User
@admin.register(User)
class OutreachUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (('Outreach', {'fields': ('role',)}),)
    add_fieldsets = UserAdmin.add_fieldsets + (('Outreach', {'fields': ('role',)}),)
