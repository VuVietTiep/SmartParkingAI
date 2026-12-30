from django.core.management.base import BaseCommand, CommandError

from parking import ai_gateway as gw


class Command(BaseCommand):
    help = "Chạy hai hàm AI trên ảnh thật và kiểm tra định dạng trả về trước khi ghép nhánh"

    def add_arguments(self, parser):
        parser.add_argument("--bien", nargs="+", default=[], help="Ảnh cổng để thử recognize_plate()")
        parser.add_argument("--bai", help="Ảnh bãi để thử detect_slots()")
        parser.add_argument("--camera", default="CAM-A", help="Lấy vùng ô của camera này")

    def handle(self, *args, **o):
        if not o["bien"] and not o["bai"]:
            raise CommandError("Truyền ảnh bằng --bien hoặc --bai")
        failed = 0
        for path in o["bien"]:
            r = gw.read_plate(path)
            failed += bool(r["error"])
            self.stdout.write(f"{path}: " + (f"LỖI {r['error']}" if r["error"] else
                f"{r['plate'] or 'không đọc được'} (điểm {r['confidence']:.2f}, khung {r['bbox']}, {r['elapsed_ms']} ms, {r['model']})"))
        if o["bai"]:
            import cv2
            from parking.models import ParkingSlot
            frame = cv2.imread(o["bai"])
            if frame is None:
                raise CommandError(f"Không đọc được ảnh {o['bai']}")
            zones = [{"slot_id": s.pk, "polygon": s.polygon} for s in
                     ParkingSlot.objects.filter(camera__code=o["camera"], maintenance=False, polygon__isnull=False)]
            if not zones:
                raise CommandError(f"Camera {o['camera']} chưa có ô nào khai báo vùng")
            try:
                rows, model = gw.read_slots(frame, zones)
                self.stdout.write(f"{o['bai']}: {len(rows)} ô, mô hình {model}")
                for r in rows:
                    self.stdout.write(f"  ô {r['slot_id']}: {r['state']} ratio={r['ratio']} confidence={r['confidence']}")
            except Exception as e:
                failed += 1
                self.stdout.write(f"{o['bai']}: LỖI {type(e).__name__}: {e}")
        if failed:
            raise CommandError(f"{failed} lần gọi chưa đúng định dạng hoặc bị lỗi")
        self.stdout.write("Đúng định dạng, có thể ghép")
