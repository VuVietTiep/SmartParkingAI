from decimal import Decimal
from uuid import uuid4

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage

from ai.plate import recognize_plate

from .models import RecognitionLog


def recognize_and_log(upload, actor, camera=None):
    """Nhận ảnh tải lên, nhận diện, lưu nhật ký. Trả về (log, result)."""
    name = default_storage.save(f"plates/{uuid4().hex}.jpg", ContentFile(upload.read()))
    result = recognize_plate(default_storage.path(name))
    log = RecognitionLog.objects.create(
        camera=camera, actor=actor, image=name,
        raw_text=result["raw_text"][:40] or None,
        score=Decimal(str(result["confidence"])),
        model=result["model"] or "none",
        elapsed_ms=result["elapsed_ms"],
    )
    return log, result


def confirm_plate(log, plate, actor, reason=None):
    """Nhân viên xác nhận hoặc sửa biển số máy đọc."""
    from ai.plate.normalize import make_plate_key
    log.confirmed = make_plate_key(plate)[:24]
    log.actor = actor
    log.reason = reason
    log.save(update_fields=["confirmed", "actor", "reason"])
    return log
