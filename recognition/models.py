from django.conf import settings
from django.db import models


class RecognitionLog(models.Model):
    # "parking" là app của TV1; đổi nhãn nếu nhóm đặt tên khác
    session = models.ForeignKey("parking.ParkingSession", models.SET_NULL,
                                null=True, blank=True, related_name="recognitions")
    camera = models.ForeignKey("parking.Camera", models.SET_NULL,
                               null=True, blank=True, related_name="recognitions")
    raw_text = models.CharField(max_length=40, null=True, blank=True)
    confirmed = models.CharField(max_length=24, null=True, blank=True)
    score = models.DecimalField(max_digits=5, decimal_places=4, null=True, blank=True)
    image = models.CharField(max_length=255, null=True, blank=True)
    model = models.CharField(max_length=64)
    elapsed_ms = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)
    reason = models.CharField(max_length=200, null=True, blank=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT,
                              related_name="recognition_logs")

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.confirmed or self.raw_text or f"Log {self.pk}"
