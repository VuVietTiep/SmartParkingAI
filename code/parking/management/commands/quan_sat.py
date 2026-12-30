import time
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from parking.ai_gateway import read_slots
from parking.models import Camera
from parking.services import record_slots


class Command(BaseCommand):
    help = "Đọc khung hình của camera bãi, gọi detect_slots() và lưu quan sát từng ô (Hình 2.6)"

    def add_arguments(self, parser):
        parser.add_argument("camera", help="Mã camera, ví dụ CAM-A")
        parser.add_argument("--nguon", help="Ảnh, video hoặc số webcam, mặc định lấy Nguồn hình của camera")
        parser.add_argument("--giay", type=float, default=2, help="Số giây giữa hai lần quan sát")
        parser.add_argument("--so-khung", type=int, default=0, help="Dừng sau số khung này, 0 là chạy đến hết")

    def handle(self, *args, **o):
        try:
            import cv2
        except ImportError:
            raise CommandError("Chưa cài OpenCV: pip install -r requirements-ai.txt")
        camera = Camera.objects.filter(code=o["camera"], role="area", active=True).first()
        if not camera:
            raise CommandError("Không có camera quan sát bãi đang dùng với mã này")
        if not camera.parkingslot_set.filter(maintenance=False, polygon__isnull=False).exists():
            raise CommandError(f"Camera {o['camera']} chưa có ô nào khai báo vùng")
        source = o["nguon"] or camera.source_ref
        if not source.isdigit() and "://" not in source and not Path(source).is_absolute():
            source = str(settings.BASE_DIR / source)
        still = cv2.imread(source) if source.lower().endswith((".jpg", ".jpeg", ".png")) else None
        video = None if still is not None else cv2.VideoCapture(int(source) if source.isdigit() else source)
        if video is not None and not video.isOpened():
            raise CommandError(f"Không mở được nguồn hình {source}")
        count, errors, is_file = 0, 0, video is not None and Path(source).is_file()
        fps = (video.get(cv2.CAP_PROP_FPS) or 25) if is_file else 0
        try:
            while not o["so_khung"] or count < o["so_khung"]:
                ok, frame = (True, still) if still is not None else video.read()
                if not ok:
                    break
                at, zones = timezone.now(), [
                    {"slot_id": s.pk, "polygon": s.polygon} for s in camera.parkingslot_set.filter(maintenance=False, polygon__isnull=False)]
                try:
                    results, model = read_slots(frame, zones)
                    record_slots(camera, results, at, model)
                    errors = 0
                except Exception as e:
                    errors += 1
                    self.stderr.write(f"Khung {count + 1}: {type(e).__name__}: {e}")
                    if errors >= 5:
                        raise CommandError("Lỗi 5 khung liên tiếp, dừng quan sát")
                count += 1
                time.sleep(o["giay"])
                for _ in range(int(fps * o["giay"]) if is_file else 5 if video is not None else 0):
                    video.grab()
        except KeyboardInterrupt:
            pass
        finally:
            if video is not None:
                video.release()
        self.stdout.write(f"Đã xử lý {count} khung hình")
