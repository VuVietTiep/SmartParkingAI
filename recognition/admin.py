from django.contrib import admin

from .models import RecognitionLog


@admin.register(RecognitionLog)
class RecognitionLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "raw_text", "confirmed", "score", "elapsed_ms")
    search_fields = ("raw_text", "confirmed")
