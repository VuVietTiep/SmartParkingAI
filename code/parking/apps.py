from django.apps import AppConfig
from django.conf import settings
from django.db.models.signals import post_save


def superuser_is_employee(instance, raw=False, **kwargs):
    if instance.is_superuser and not raw:
        from .models import Employee
        Employee.objects.get_or_create(user=instance, defaults={"code": f"QT{instance.pk:03d}", "name": instance.username[:120]})


class ParkingConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'parking'
    verbose_name = "Bãi đỗ xe"

    def ready(self):
        post_save.connect(superuser_is_employee, sender=settings.AUTH_USER_MODEL, dispatch_uid="superuser_is_employee")
