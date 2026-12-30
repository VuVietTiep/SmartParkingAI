from datetime import timedelta
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from parking import services
from parking.models import Camera, Customer, ParkingArea, ParkingSession, ParkingSlot, PricingPolicy, Vehicle, VehicleType


class Command(BaseCommand):
    help = "Tạo loại xe, khu, ô, camera và bảng giá giả định theo báo cáo. Thêm --demo để có lượt gửi mẫu."

    def add_arguments(self, parser):
        parser.add_argument("--demo", action="store_true", help="Tạo thêm khách, vé và lượt gửi trong 7 ngày gần nhất")

    @transaction.atomic
    def handle(self, *args, **o):
        types = {}
        for code, name, base, step, month in [("XM", "Xe máy", 5000, 2000, 150000), ("OTO", "Ô tô", 20000, 10000, 1500000)]:
            types[code], _ = VehicleType.objects.get_or_create(code=code, defaults={"name": name})
            if not PricingPolicy.objects.filter(type=types[code]).exists():
                PricingPolicy.objects.create(type=types[code], valid_from=timezone.now() - timedelta(days=60),
                                             base_fee=base, step_fee=step, monthly_fee=month)
        for code, t, capacity, mode in [("A", "OTO", 20, "slot"), ("B", "OTO", 20, "slot"), ("C", "XM", 60, "count")]:
            area, _ = ParkingArea.objects.get_or_create(code=code, defaults={"type": types[t], "capacity": capacity, "mode": mode})
            if mode == "slot":
                cam, _ = Camera.objects.get_or_create(code=f"CAM-{code}", defaults={"area": area, "role": "area", "source_ref": f"video/khu_{code.lower()}.mp4"})
                for n in range(1, capacity + 1):
                    ParkingSlot.objects.get_or_create(area=area, code=f"{code}{n:02d}", defaults={"camera": cam})
        for code, role in [("CAM-VAO", "entry"), ("CAM-RA", "exit")]:
            Camera.objects.get_or_create(code=code, defaults={"role": role, "source_ref": "webcam"})
        if o["demo"]:
            self.demo(types)
        self.stdout.write("Đã tạo dữ liệu mẫu")

    def demo(self, types):
        user = get_user_model().objects.filter(is_superuser=True, is_active=True).first()
        if not user:
            raise CommandError("Hãy chạy createsuperuser trước khi dùng --demo")
        if ParkingSession.objects.exists():
            raise CommandError("Đã có lượt gửi, không trộn thêm dữ liệu mẫu")
        now, areas = timezone.now(), {a.code: a for a in ParkingArea.objects.all()}
        for n in range(1, 4):
            c = Customer.objects.create(code=f"KH{n:03d}", name=f"Khách mẫu {n}", phone=f"090000000{n}", verified_at=now)
            Vehicle.objects.create(type=types["OTO"], customer=c, plate_raw=f"30A-100.0{n}", plate_key=f"30A1000{n}", verified_at=now)
        first = Customer.objects.get(code="KH001")
        m = services.issue_pass(first, "30A-100.01", types["OTO"], timezone.localtime(now).replace(hour=0, minute=0, second=0, microsecond=0), 1, user)
        services.pay(m.invoice.pk, user, "bank", uuid4().hex, m.invoice.amount, now=now)
        for d in range(7, 0, -1):
            for n in range(2 + d % 3):
                car = n % 2 == 0
                plate = f"30A-100.0{2 + n % 2}" if n == 0 else f"{'51F' if car else '29B1'}-{d}{n}2.{d}{n}"
                start = now - timedelta(days=d, hours=n)
                s = services.check_in(plate, areas["A" if car else "C"], user, uuid4().hex, reason="dữ liệu mẫu", now=start)
                end = start + timedelta(minutes=70 + 55 * n + 20 * d)
                s = services.request_exit(s.pk, user, plate, reason="dữ liệu mẫu", now=end)
                services.pay(s.invoice.pk, user, "cash" if n else "bank", uuid4().hex, s.invoice.amount, now=end)
        for n, (plate, code) in enumerate([("30A-100.01", "A"), ("30A-100.03", "A"), ("51G-222.33", "B"), ("29C1-456.78", "C")]):
            services.check_in(plate, areas[code], user, uuid4().hex, reason="dữ liệu mẫu", now=now - timedelta(minutes=30 + 45 * n) if n else now)
