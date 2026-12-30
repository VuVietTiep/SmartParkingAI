from django.apps import apps
from django.contrib import admin

from . import models as m

admin.site.site_header = "Quản trị bãi đỗ xe"

READ_ONLY = {m.ParkingSession, m.Invoice, m.Payment, m.MonthlyPass, m.RecognitionLog, m.SlotObservation, m.ActivityLog}


class ParkingAdmin(admin.ModelAdmin):
    def has_delete_permission(self, request, obj=None):
        return False

    def has_add_permission(self, request):
        return self.model not in READ_ONLY and super().has_add_permission(request)

    def has_change_permission(self, request, obj=None):
        if self.model in READ_ONLY or (self.model is m.PricingPolicy and obj):
            return False
        return super().has_change_permission(request, obj)


for model in apps.get_app_config("parking").get_models():
    fields = [f.name for f in model._meta.fields]
    admin.site.register(model, ParkingAdmin, list_display=fields[:7],
                        exclude=["plate_key"] if model is m.Vehicle else None)
