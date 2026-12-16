from django.contrib.auth.models import AbstractUser
from django.db import models

class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = 'admin', 'Administrator'
        BD = 'bd', 'Business Development'
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.BD)
    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(role__in=['admin', 'bd']), name='valid_user_role')]
    @property
    def is_administrator(self):
        return self.is_active and (self.is_superuser or self.role == self.Role.ADMIN)
