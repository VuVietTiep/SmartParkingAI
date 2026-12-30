import time
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q

from parking.models import ActivityLog, ParkingSession, RecognitionLog


class Command(BaseCommand):
    help = "Xóa ảnh cũ hơn số ngày cho trước, giữ ảnh của lượt chưa đóng và ghi nhật ký (NF11)"

    def add_arguments(self, parser):
        parser.add_argument("--ngay", type=int, default=30)
        parser.add_argument("--tai-khoan", help="Người đứng tên nhật ký, mặc định là quản trị viên đầu tiên")

    def handle(self, *args, **o):
        if o["ngay"] < 1:
            raise CommandError("--ngay phải từ 1 trở lên")
        users = get_user_model().objects.filter(is_active=True)
        actor = users.filter(username=o["tai_khoan"]).first() if o["tai_khoan"] else users.filter(is_superuser=True).first()
        if not actor:
            raise CommandError("Cần một tài khoản đứng tên nhật ký, dùng --tai-khoan")
        limit, names = time.time() - o["ngay"] * 86400, []
        for p in (Path(settings.MEDIA_ROOT) / "uploads").glob("*"):
            name = f"uploads/{p.name}"
            busy = ParkingSession.objects.filter(Q(entry_image=name) | Q(exit_image=name), status__in=ParkingSession.UNFINISHED)
            if p.is_file() and p.stat().st_mtime < limit and not busy.exists():
                names.append(name)
        with transaction.atomic():
            for name in names:
                RecognitionLog.objects.filter(image=name).update(image=None)
                ParkingSession.objects.filter(entry_image=name).update(entry_image=None)
                ParkingSession.objects.filter(exit_image=name).update(exit_image=None)
            if names:
                ActivityLog.objects.create(actor=actor, action="xóa ảnh quá hạn", entity="Image", object_id=str(len(names)),
                                           before={"anh": names}, reason=f"quá {o['ngay']} ngày")
        for name in names:
            (Path(settings.MEDIA_ROOT) / name).unlink(missing_ok=True)
        self.stdout.write(f"Đã xóa {len(names)} ảnh")
