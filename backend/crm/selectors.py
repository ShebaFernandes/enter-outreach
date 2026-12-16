"""Apply scope before search, filtering or detail lookup."""
from .models import Company, Lead

def visible(queryset, user):
    if user.is_administrator:
        return queryset
    if queryset.model == Company:
        return queryset.filter(owner=user)
    if queryset.model == Lead:
        return queryset.filter(owner=user, company__owner=user)
    return queryset.filter(company__owner=user)
