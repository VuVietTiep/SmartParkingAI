import io
import os
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import CommandError, call_command
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.utils import timezone
from openpyxl import load_workbook
from PIL import Image

from . import ai_gateway, services
from .models import *
from .models import ActivityLog

HOUR = timedelta(hours=1)


def key():
    return uuid4().hex


def photo():
    f = io.BytesIO()
    Image.new("RGB", (60, 40), "white").save(f, "JPEG")
    return SimpleUploadedFile("a.jpg", f.getvalue(), "image/jpeg")


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed", stdout=io.StringIO())
        cls.boss = User.objects.create_user("sep", is_staff=True)
        cls.nv = User.objects.create_user("nv")
        cls.nv2 = User.objects.create_user("nv2")
        for n, u in enumerate([cls.boss, cls.nv, cls.nv2]):
            Employee.objects.create(user=u, code=f"NV{n}", name=u.username)
        cls.a, cls.b, cls.c = ParkingArea.objects.order_by("code")
        cls.now = timezone.now()
        cls.kh = Customer.objects.create(code="KH1", name="Khách 1", user=User.objects.create_user("kh1"), verified_at=cls.now)
        cls.kh2 = Customer.objects.create(code="KH2", name="Khách 2", user=User.objects.create_user("kh2"), verified_at=cls.now)

    def vao(self, plate="30A-123.45", area=None, hours=3.5, **kw):
        kw.setdefault("reason", "nhập tay")
        return services.check_in(plate, area or self.a, self.nv, kw.pop("k", None) or key(), now=self.now - timedelta(hours=hours), **kw)

    def ra(self, s, plate="30A12345", user=None, **kw):
        kw.setdefault("reason", "nhập tay")
        return services.request_exit(s.pk, user or self.nv, plate, now=self.now, **kw)

    def thu(self, inv, **kw):
        return services.pay(inv.pk, kw.pop("user", self.nv), "cash", kw.pop("k", None) or key(), inv.amount, **kw)

    def ve(self, plate="30A-123.45", start=None, months=1, customer=None, paid=True):
        m = services.issue_pass(customer or self.kh, plate, self.a.type, start or self.now, months, self.nv)
        if paid:
            self.thu(m.invoice)
            m.refresh_from_db()
        return m


class FeeTest(Base):
    def test_fr15_bang_2_11(self):
        p = PricingPolicy.objects.get(type=self.a.type)
        at = lambda d, h, m: timezone.make_aware(datetime(2026, 12, d, h, m))
        for start, end, fee in [((1, 8, 0), (1, 10, 0), 20000), ((1, 8, 0), (1, 10, 1), 30000),
                                ((1, 8, 0), (1, 11, 30), 40000), ((1, 23, 30), (2, 1, 0), 20000)]:
            self.assertEqual(services.calc_fee(p, at(*start), at(*end))["total"], fee)
        d = services.calc_fee(p, at(1, 8, 0), at(1, 11, 30))
        self.assertEqual((d["seconds"], d["steps"], d["billed_minutes"]), (12600, 2, 240))

    def test_br09_thoi_luong_khong_hop_le(self):
        p = PricingPolicy.objects.get(type=self.a.type)
        for end in (self.now, self.now - HOUR):
            with self.assertRaises(ValueError):
                services.calc_fee(p, self.now, end)


class EntryTest(Base):
    def test_fr06_fr13_br04_mot_luot_mo(self):
        k = key()
        s = self.vao(k=k)
        self.assertEqual(s, self.vao("29X9999", k=k))
        self.assertEqual(s, self.vao("30a12345"))
        self.assertEqual((ParkingSession.objects.count(), Vehicle.objects.count()), (1, 1))
        with self.assertRaises(IntegrityError), transaction.atomic():
            ParkingSession.objects.create(code="X", vehicle=s.vehicle, area=s.area, policy=s.policy, entry_at=self.now,
                                          entry_by=self.nv, request_key=key(), status="awaiting_payment")

    def test_br15_thieu_anh_phai_co_ly_do(self):
        with self.assertRaisesMessage(ValueError, "lý do"):
            self.vao(reason="")
        s = self.vao(reason="camera hỏng")
        self.assertTrue(ActivityLog.objects.filter(object_id=s.code, reason="camera hỏng").exists())

    def test_br05_br20_suc_chua(self):
        ParkingArea.objects.filter(pk=self.a.pk).update(capacity=2)
        ParkingSlot.objects.filter(area=self.a, code="A01").update(maintenance=True)
        s = self.vao()
        with self.assertRaisesMessage(ValueError, "đầy"):
            self.vao("29A1")
        self.assertEqual(self.ra(s).status, "awaiting_payment")
        with self.assertRaisesMessage(ValueError, "đầy"):
            self.vao("29A1")
        self.assertFalse(Vehicle.objects.filter(plate_key="29A1").exists())
        self.thu(s.invoice)
        self.vao("29A1")

    def test_sai_loai_xe_va_ngung_dung(self):
        self.vao("29A1", hours=5)
        s = ParkingSession.objects.get()
        services.cancel_session(s.pk, self.boss, "tạo nhầm")
        with self.assertRaisesMessage(ValueError, "loại xe"):
            self.vao("29A1", self.c)
        VehicleType.objects.filter(code="OTO").update(active=False)
        with self.assertRaisesMessage(ValueError, "ngừng"):
            self.vao("29A2")

    def test_xe_khong_bien_co_ma_tam(self):
        s = self.vao("", self.c)
        self.assertTrue(s.vehicle.temp_code)
        self.assertEqual(services.find_open_session(s.vehicle.temp_code), s)
        self.assertEqual(self.ra(s, s.vehicle.temp_code).status, "awaiting_payment")

    def test_camera_bao_het_o_phai_xac_minh_tai_bai(self):
        cam = Camera.objects.get(code="CAM-A")
        for t in (4, 2, 0):
            services.record_slots(cam, [{"slot_id": x.pk, "state": "occupied", "confidence": 1} for x in self.a.parkingslot_set.all()],
                                  self.now - timedelta(seconds=t))
        with self.assertRaisesMessage(ValueError, "tại bãi"):
            self.vao(hours=0)
        self.vao(hours=0, on_site=True)


class ExitTest(Base):
    def test_fr14_fr16_fr17_thu_tien_roi_moi_dong(self):
        s = self.ra(self.vao())
        inv = s.invoice
        self.assertEqual((s.status, s.exit_at, inv.amount, inv.status), ("awaiting_payment", None, 40000, "unpaid"))
        self.thu(inv, success=False, reason="lỗi chuyển khoản")
        inv.refresh_from_db()
        self.assertEqual(inv.status, "unpaid")
        k = key()
        for again in (k, k, key()):
            self.assertEqual(self.thu(inv, k=again).status, "paid")
        s.refresh_from_db()
        self.assertEqual((s.status, s.exit_by, s.fee), ("closed", self.nv, 40000))
        self.assertEqual(Payment.objects.filter(status="success").count(), 1)
        self.assertEqual(Payment.objects.filter(status="failed", paid_at=None).count(), 1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Payment.objects.create(invoice=inv, amount=1, method="cash", status="success", request_key=key(), cashier=self.nv)

    def test_br12_lech_bien_cho_xac_minh(self):
        s = self.vao()
        with self.assertRaises(ValueError):
            self.ra(s, "SAI1", reason="")
        self.assertEqual(self.ra(s, "SAI1", reason="khác biển").status, "verifying")
        with self.assertRaises(ValueError):
            self.ra(s)
        with self.assertRaises(ValueError):
            services.verify_session(s.pk, self.nv, "tự duyệt")
        self.assertEqual(services.verify_session(s.pk, self.boss, "đối chiếu giấy tờ").status, "open")
        self.assertEqual(self.ra(s, reason="").status, "awaiting_payment")

    def test_anh_khong_khop_du_bien_trung(self):
        self.assertEqual(self.ra(self.vao(), suspicious=True, reason="khác màu xe").status, "verifying")

    def test_huy_luot_va_mien_phi(self):
        s = self.vao()
        with self.assertRaises(ValueError):
            services.cancel_session(s.pk, self.nv, "x")
        self.assertEqual(services.cancel_session(s.pk, self.boss, "tạo nhầm").status, "cancelled")
        s = self.ra(self.vao())
        with self.assertRaises(ValueError):
            services.cancel_session(s.pk, self.boss, "đã chờ thu")
        with self.assertRaises(ValueError):
            services.waive(s.pk, self.nv, "x")
        s = services.waive(s.pk, self.boss, "xe công vụ")
        self.assertEqual((s.status, s.fee, s.waiver_reason, s.invoice.status), ("closed", 0, "xe công vụ", "cancelled"))
        with self.assertRaises(ValueError):
            self.thu(s.invoice)

    def test_chot_lai_phi_va_so_tien_cu(self):
        s = self.ra(self.vao())
        services.requote(s.pk, self.nv, self.now + HOUR)
        with self.assertRaisesMessage(ValueError, "thay đổi"):
            services.pay(s.invoice.pk, self.nv, "cash", key(), 40000)
        s.invoice.refresh_from_db()
        self.assertEqual(s.invoice.amount, 50000)


class PriceAndPassTest(Base):
    def test_br07_br10_ve_thang(self):
        m = self.ve(paid=False)
        self.assertEqual((m.status, m.invoice.amount, m.invoice.status), ("pending", 1500000, "unpaid"))
        s = self.vao(hours=-1)
        self.assertIsNone(s.monthly_pass)
        services.cancel_session(s.pk, self.boss, "thử")
        self.thu(m.invoice)
        s = self.vao(hours=-1)
        self.assertEqual((s.monthly_pass, s.customer), (m, self.kh))
        s = services.request_exit(s.pk, self.nv, "30A12345", reason="tay", now=self.now + 5 * HOUR)
        self.assertEqual((s.status, s.fee), ("closed", 0))
        self.assertEqual(Invoice.objects.count(), 1)
        services.set_pass(m.pk, self.boss, "lock", "nợ")
        self.assertIsNone(self.vao(hours=-9).monthly_pass)

    def test_br08_ky_ve_khong_chong(self):
        m = self.ve()
        with self.assertRaisesMessage(ValueError, "chồng"):
            self.ve(start=m.end_at - timedelta(days=1))
        self.assertEqual(self.ve(start=m.end_at).start_at, m.end_at)
        s = services.check_in("30A12345", self.a, self.nv, key(), reason="x", now=m.end_at)
        self.assertNotEqual(s.monthly_pass, m)

    def test_ve_sai_khach_va_ngay(self):
        self.ve()
        with self.assertRaisesMessage(ValueError, "khách hàng khác"):
            self.ve(customer=self.kh2, start=self.now + timedelta(days=90))
        with self.assertRaisesMessage(ValueError, "quá khứ"):
            self.ve("29A1", start=self.now - timedelta(days=2))
        with self.assertRaises(ValueError):
            services.set_pass(MonthlyPass.objects.get().pk, self.nv, "lock", "x")

    def test_cong_thang_cuoi_thang(self):
        t = timezone.make_aware(datetime(2026, 1, 31))
        self.assertEqual(services.add_months(t, 1).date().isoformat(), "2026-02-28")
        self.assertEqual(services.add_months(t, 11).date().isoformat(), "2026-12-31")

    def test_fr10_br18_br19_gia_moi(self):
        s, old = self.vao(), PricingPolicy.objects.get(type=self.a.type)
        data = dict(type=self.a.type, base_fee=30000, step_fee=1, monthly_fee=1)
        new = PricingPolicy(valid_from=self.now, **data)
        new.full_clean()
        new.save()
        old.refresh_from_db()
        self.assertEqual(old.valid_to, new.valid_from)
        self.assertEqual(self.ra(s).invoice.amount, 40000)
        self.assertEqual(services.policy_at(self.a.type, self.now), new)
        with self.assertRaises(ValidationError):
            PricingPolicy(valid_from=self.now - HOUR, **data).full_clean()


class SlotTest(Base):
    def setUp(self):
        self.cam, self.slot = Camera.objects.get(code="CAM-A"), ParkingSlot.objects.get(code="A01")

    def xem(self, *frames, after=0):
        for ago, value in frames:
            r = {"slot_id": self.slot.pk, "state": "unknown", "confidence": 0.5}
            r |= {"ratio": value} if isinstance(value, float) else {"state": value}
            services.record_slots(self.cam, [r], self.now - timedelta(seconds=ago))
        self.slot.refresh_from_db()
        return services.slot_states([self.slot], self.now + timedelta(seconds=after))[0][1]

    def test_bang_1_4_nguong(self):
        for r, state in [(0.6, "occupied"), (0.45, "occupied"), (0.44, "unknown"), (0.16, "unknown"), (0.15, "free"), (0.0, "free")]:
            self.assertEqual(services.classify_ratio(r), state)

    def test_ba_khung_lien_tiep_va_anh_cu(self):
        self.assertEqual(self.xem(), "unknown")
        self.assertEqual(self.xem((6, 0.6), (4, 0.6)), "checking")
        self.assertEqual(self.xem((2, 0.6)), "occupied")
        self.assertEqual(self.xem(after=9), "unknown")
        self.assertEqual(self.xem((1, 0.0)), "checking")
        self.assertEqual(self.xem((0, 0.3)), "unknown")

    def test_bao_tri_va_doi_vung(self):
        self.assertEqual(self.xem((4, "free"), (2, "free"), (0, "free")), "free")
        self.slot.polygon = [[0, 0], [1, 0], [1, 1]]
        self.slot.full_clean()
        self.slot.save()
        self.assertEqual((self.slot.zone_version, self.xem()), (2, "unknown"))
        self.slot.maintenance = True
        self.slot.save()
        self.assertEqual(self.xem((0, "free")), "maintenance")
        self.assertEqual(self.a.free_count(), 19)

    def test_fr19_tong_trang_thai_va_quan_sat_khong_tao_luot(self):
        self.xem((0, "occupied"))
        x = services.area_summary(self.a)
        self.assertEqual(sum(x["counts"].values()), 20)
        self.assertFalse(ParkingSession.objects.exists())
        with self.assertRaises(ValueError):
            services.record_slots(Camera.objects.get(code="CAM-B"), [{"slot_id": self.slot.pk, "state": "free"}])


class CorrectionTest(Base):
    def test_sua_bien_nhap_nham_chuyen_dung_xe_va_ve(self):
        m = self.ve()
        s = self.vao("30A-123.46", hours=-1)
        with self.assertRaisesMessage(ValueError, "lý do"):
            services.correct_plate(s.pk, self.nv, "30A-123.45", " ")
        s = services.correct_plate(s.pk, self.nv, "30A-123.45", "gõ nhầm")
        self.assertEqual((s.vehicle.plate_key, s.entry_plate, s.monthly_pass, s.customer), ("30A12345", "30A12345", m, self.kh))
        self.assertTrue(Vehicle.objects.filter(plate_key="30A12346").exists())
        a = ActivityLog.objects.get(action="sửa biển số")
        self.assertEqual((a.before, a.after), ({"bien": "30A-123.46"}, {"bien": "30A-123.45"}))

    def test_sua_bien_bi_chan(self):
        s, other = self.vao("29A1"), self.vao("29A2")
        for plate in ("29a.1", "29A2", ""):
            with self.assertRaises(ValueError):
                services.correct_plate(s.pk, self.nv, plate, "thử")
        self.ra(other, "SAI", reason="lệch")
        with self.assertRaises(ValueError):
            services.correct_plate(other.pk, self.nv, "29A3", "thử")
        self.assertEqual(services.correct_plate(other.pk, self.boss, "29A3", "nhầm lúc vào").status, "verifying")
        self.ra(s, "29A1")
        with self.assertRaisesMessage(ValueError, "chưa chốt phí"):
            services.correct_plate(s.pk, self.boss, "29A9", "thử")

    def test_ve_mua_sau_khi_xe_vao_khong_ap_dung(self):
        s = self.vao(hours=1)
        self.ve()
        s = services.correct_plate(self.vao("29A1", hours=1).pk, self.nv, "29A7", "nhầm")
        self.assertIsNone(s.monthly_pass)

    def test_mat_ve(self):
        s = self.vao()
        self.ra(s, "SAI", reason="nhìn nhầm")
        services.verify_session(s.pk, self.boss, "đúng xe")
        with self.assertRaisesMessage(ValueError, "mất vé"):
            self.ra(s, reason="", lost_ticket=True)
        self.ra(s, reason="đối chiếu đăng ký xe", lost_ticket=True)
        self.assertEqual(ActivityLog.objects.get(action="khách mất vé").reason, "đối chiếu đăng ký xe")

    def test_chot_ca(self):
        self.thu(self.ra(self.vao()).invoice, now=self.now)
        self.thu(self.ra(self.vao("29A2"), "29A2").invoice, user=self.nv2, now=self.now)
        x = services.shift_summary(self.nv, self.now)
        self.assertEqual((x["cash"], x["bank"], x["count"]), (40000, 0, 1))
        with self.assertRaisesMessage(ValueError, "-10.000"):
            services.close_shift(self.nv, 30000, now=self.now)
        self.assertEqual(services.close_shift(self.nv, 30000, "thối nhầm", self.now), -10000)
        self.assertEqual(services.shift_summary(self.nv)["count"], 0)
        with self.assertRaisesMessage(ValueError, "chưa có khoản thu"):
            services.close_shift(self.nv, 0)
        self.assertEqual(services.shift_summary(self.nv2)["cash"], 40000)


class GatewayTest(Base):
    GOOD = {"plate": "30A-1", "confidence": 0.5, "bbox": [1, 2, 3, 4]}

    def test_dinh_dang_bien_so(self):
        self.assertEqual(ai_gateway.check_plate(self.GOOD)["model"], "không rõ")
        for bad in ({"bbox": [3, 2, 1, 4]}, {"bbox": [1, 2]}, {"confidence": 1.2}, {"confidence": "cao"}, {"confidence": float("nan")}, {"plate": 5}):
            with self.assertRaises(ValueError, msg=bad):
                ai_gateway.check_plate({**self.GOOD, **bad})
        for bad in (None, {"plate": "x"}):
            with self.assertRaises(ValueError):
                ai_gateway.check_plate(bad)

    def test_dinh_dang_o_do(self):
        zones = [{"slot_id": 1}, {"slot_id": 2}]
        ok = [{"slot_id": 1, "state": "free", "confidence": 0.9}, {"slot_id": 2, "ratio": 0.6}]
        self.assertEqual(len(ai_gateway.check_slots(ok, zones)), 2)
        for bad in (ok[:1], ok + ok[:1], [ok[0], {"slot_id": 3, "ratio": 0}], [ok[0], {"slot_id": 2, "state": "co xe"}], [ok[0], {"slot_id": 2, "ratio": 2}]):
            with self.assertRaises(ValueError):
                ai_gateway.check_slots(bad, zones)

    def test_mo_hinh_loi_van_nhap_tay_duoc(self):
        for error in (ImportError("thiếu thư viện"), RuntimeError("hỏng")):
            with patch("ai.plate.recognize_plate", side_effect=error), self.assertLogs("parking.ai_gateway", "ERROR"):
                r = ai_gateway.read_plate("x.jpg")
            self.assertIsNone(r["plate"])
            self.assertIn(str(error), r["error"])

    def test_quan_sat_va_kiem_tra_ai(self):
        import types
        slot = ParkingSlot.objects.get(code="A01")
        slot.polygon = [[0, 0], [1, 0], [1, 1]]
        slot.save()
        fake = types.SimpleNamespace(imread=lambda p: "khung")
        out = io.StringIO()
        with patch.dict("sys.modules", cv2=fake), patch("time.sleep"):
            with patch("ai.slots.detect_slots", side_effect=lambda f, z: [{"slot_id": x["slot_id"], "ratio": 0.7} for x in z]):
                call_command("quan_sat", "CAM-A", nguon="a.jpg", so_khung=3, stdout=out)
                call_command("kiem_tra_ai", bai="a.jpg", stdout=out)
            self.assertEqual(services.slot_states([slot])[0][1], "occupied")
            with patch("ai.slots.detect_slots", return_value=[]), self.assertRaises(CommandError):
                call_command("quan_sat", "CAM-A", nguon="a.jpg", stdout=out, stderr=io.StringIO())
            with patch("ai.slots.detect_slots", return_value=[]), self.assertRaises(CommandError):
                call_command("kiem_tra_ai", bai="a.jpg", stdout=out)


class WebTest(Base):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        o = override_settings(MEDIA_ROOT=self.tmp.name)
        o.enable()
        self.addCleanup(o.disable)

    def doc(self, plate="30A-123.45", **kw):
        with patch("ai.plate.recognize_plate", return_value={"plate": plate, "confidence": 0.91, "bbox": [1, 2, 30, 20], "model": "thu"}):
            return self.client.post("/doc-bien/", {"image": photo(), **kw})

    def test_fr12_br14_doc_bien_roi_sua(self):
        self.client.force_login(self.nv)
        r = self.doc("3OA-123.45").json()
        self.assertEqual((r["plate"], r["bbox"]), ("3OA-123.45", [1, 2, 30, 20]))
        self.assertFalse(ParkingSession.objects.exists())
        data = {"request_key": key(), "log": r["log"], "plate": "30A-123.45", "area": self.a.pk}
        self.assertContains(self.client.post("/xe-vao/", data), "phải ghi lý do")
        self.client.post("/xe-vao/", {**data, "reason": "nhầm O và 0"})
        s, lg = ParkingSession.objects.get(), RecognitionLog.objects.get()
        self.assertEqual((lg.raw_text, lg.confirmed, lg.session, lg.model), ("3OA-123.45", "30A12345", s, "thu"))
        self.assertEqual(s.entry_image.name, lg.image.name)
        a = ActivityLog.objects.get(action="sửa biển số")
        self.assertEqual((a.before, a.after, a.reason), ({"bien": "3OA-123.45"}, {"bien": "30A12345"}, "nhầm O và 0"))

    def test_anh_khong_hop_le(self):
        self.client.force_login(self.nv)
        for f in (SimpleUploadedFile("a.jpg", b"x"), SimpleUploadedFile("a.svg", b"<svg/>")):
            self.assertEqual(self.client.post("/doc-bien/", {"image": f}).status_code, 400)
        self.assertEqual(self.client.post("/doc-bien/").status_code, 400)

    def test_luong_day_du_tren_web(self):
        self.client.force_login(self.nv)
        s = self.vao()
        r = self.doc(role="exit").json()
        self.assertRedirects(self.client.post("/xe-ra/", {"plate": "30a12345", "log": r["log"]}), f"/xe-ra/{s.pk}/?log={r['log']}")
        self.client.post(f"/xe-ra/{s.pk}/", {"action": "exit", "plate": "30A-123.45", "log": r["log"]})
        page = self.client.get(f"/xe-ra/{s.pk}/")
        inv = page.context["invoice"]
        self.assertContains(page, "Thu tiền")
        data = {"action": "pay", "method": "cash", "amount": inv.amount, "request_key": key()}
        self.client.post(f"/xe-ra/{s.pk}/", data)
        self.client.post(f"/xe-ra/{s.pk}/", data)
        s.refresh_from_db()
        self.assertEqual((s.status, Payment.objects.count(), bool(s.exit_image)), ("closed", 1, True))

    def test_fr01_fr02_fr04_nf05_nf06_phan_quyen(self):
        s = self.vao()
        code = lambda url, method="get", **d: getattr(self.client, method)(url, d).status_code
        self.assertEqual(code("/"), 302)
        self.client.force_login(self.kh.user)
        for url in ["/xe-vao/", "/xe-ra/", f"/xe-ra/{s.pk}/", "/hoa-don/", "/ve-thang/", "/nhat-ky/", "/ql/khu/", "/media/uploads/a.jpg",
                    "/chot-ca/", "/api/doanh-thu/", f"/xe-ra/{s.pk}/ve/", f"/xe/{s.vehicle_id}/", f"/khach/{self.kh.pk}/"]:
            self.assertEqual(code(url), 403, url)
        for url in ["/cua-toi/", "/api/bai/", "/bang-gia/", "/ho-so/"]:
            self.assertEqual(code(url), 200, url)
        self.client.force_login(self.nv)
        for url in ["/api/doanh-thu/", "/nhat-ky/", "/nhan-vien/", "/ql/o-do/tao-nhieu/", "/ql/bang-gia/them/", f"/ql/khu/{self.a.pk}/"]:
            self.assertEqual(code(url), 403, url)
        self.assertEqual(code(f"/ql/khu/{self.a.pk}/", "post", code="A", capacity=1), 403)
        for url in ["/", "/xe-vao/", "/xe-ra/", f"/xe-ra/{s.pk}/", f"/xe-ra/{s.pk}/ve/", "/api/bai/", "/ve-thang/", "/hoa-don/", "/ho-so/",
                    "/chot-ca/", "/bang-gia/", f"/xe/{s.vehicle_id}/", f"/khach/{self.kh.pk}/"] + [
                f"/ql/{k}/" for k in ["xe", "khach", "loai-xe", "khu", "o-do", "bang-gia", "camera"]]:
            self.assertEqual(code(url), 200, url)
        Employee.objects.filter(user=self.nv).update(active=False)
        self.assertEqual(code("/xe-vao/"), 403)
        self.client.force_login(self.boss)
        for url in ["/api/doanh-thu/", "/nhat-ky/", "/nhan-vien/", "/ql/o-do/tao-nhieu/"] + [f"/ql/{k}/them/" for k in ["xe", "khach", "loai-xe", "khu", "o-do", "bang-gia", "camera"]]:
            self.assertEqual(code(url), 200, url)
        User.objects.filter(pk=self.boss.pk).update(is_staff=False)
        self.assertEqual(code("/nhat-ky/"), 403)

    def test_fr24_br17_khach_chi_xem_cua_minh(self):
        m = self.ve()
        s = self.vao(hours=-1)
        self.client.force_login(self.kh.user)
        self.assertContains(self.client.get("/cua-toi/"), s.code)
        self.assertEqual(self.client.get(f"/hoa-don/{m.invoice.number}/").status_code, 200)
        self.assertEqual(self.client.post(f"/hoa-don/{m.invoice.number}/", {"action": "pay"}).status_code, 403)
        self.client.force_login(self.kh2.user)
        self.assertNotContains(self.client.get("/cua-toi/"), s.code)
        self.assertEqual(self.client.get(f"/hoa-don/{m.invoice.number}/").status_code, 403)
        Vehicle.objects.update(customer=self.kh2)
        self.assertNotContains(self.client.get("/cua-toi/"), s.code)
        d = self.client.get("/api/bai/").json()["areas"][0]
        self.assertFalse({"opened", "diff"} & set(d) or any("at" in x for x in d["slots"]))

    def test_nhan_vien_chi_thay_phieu_minh_lap(self):
        inv = self.ra(self.vao()).invoice
        self.thu(inv)
        self.client.force_login(self.nv2)
        self.assertNotContains(self.client.get("/hoa-don/"), inv.number)
        self.assertEqual(self.client.get(f"/hoa-don/{inv.number}/").status_code, 403)
        self.client.force_login(self.nv)
        self.assertContains(self.client.get("/hoa-don/"), inv.number)

    def test_fr20_fr21_fr22_doanh_thu_va_loc(self):
        self.thu(self.ra(self.vao()).invoice, now=self.now)
        self.ve("29A1")
        self.ra(self.vao("51F1"), "51F1")
        self.client.force_login(self.boss)
        r = self.client.get("/api/doanh-thu/").json()
        self.assertEqual(r["total"], sum(p.amount for p in Payment.objects.filter(status="success")))
        self.assertEqual((sum(d["session"] for d in r["days"]), sum(d["monthly"] for d in r["days"])), (40000, 1500000))
        self.assertEqual(self.client.get("/api/doanh-thu/?den=2020-01-01").json()["total"], 0)
        self.assertEqual(self.client.get("/hoa-don/").context["total"], 1540000)
        day = timezone.localdate(self.now - timedelta(hours=3.5))
        self.assertEqual(len(self.client.get(f"/?q=30a-1&tt=closed&tu={day}&den={day}").context["items"]), 1)
        self.assertEqual(len(self.client.get(f"/?q=30a-1&tt=open&tu={day}").context["items"]), 0)
        sheet = load_workbook(io.BytesIO(self.client.get("/?q=30a-1&tt=closed&xuat=1").content)).active
        rows = list(sheet.values)
        self.assertIn("30a-1", rows[0][1])
        self.assertEqual((len(rows), rows[2][6]), (3, 40000))
        last = list(load_workbook(io.BytesIO(self.client.get("/hoa-don/?xuat=1").content)).active.values)[-1]
        self.assertEqual(last[5], 1540000)

    def test_fr03_fr04_tai_khoan(self):
        self.client.force_login(self.boss)
        pw = key() + "Aa!"
        data = {"username": "moi", "password1": pw, "password2": pw, "code": "M1", "name": "Mới"}
        self.client.post("/nhan-vien/", data)
        e = Employee.objects.get(code="M1")
        self.assertContains(self.client.post("/nhan-vien/", {**data, "code": "M2"}), "errorlist")
        self.client.post("/nhan-vien/", {"toggle": e.pk})
        e.refresh_from_db()
        self.assertFalse(e.active or e.user.is_active)
        self.assertFalse(self.client_class().login(username="moi", password=pw))
        self.client.post(f"/khach/{self.kh.pk}/khoa/")
        self.assertFalse(User.objects.get(pk=self.kh.user_id).is_active)

    def test_fr05_fr08_fr09_danh_muc(self):
        self.vao()
        self.client.force_login(self.boss)
        self.assertContains(self.client.get("/ql/khach/?q=KH2"), "Khách 2")
        self.assertNotContains(self.client.get("/ql/khach/?q=KH2"), "Khách 1")
        ParkingSlot.objects.filter(area=self.a).delete()
        data = {"code": "A", "type": self.a.type_id, "mode": "slot", "active": "on", "reason": "thử"}
        self.assertContains(self.client.post(f"/ql/khu/{self.a.pk}/", {**data, "capacity": 0}), "Nhỏ hơn số lượt")
        self.assertEqual(self.client.post(f"/ql/khu/{self.a.pk}/", {**data, "capacity": 1}).status_code, 302)
        slot = {"area": self.b.pk, "code": "B01"}
        self.assertContains(self.client.post("/ql/o-do/them/", slot), "errorlist")
        self.assertContains(self.client.post("/ql/xe/them/", {"type": self.a.type_id, "plate_raw": "30a 12345"}), "đã có hồ sơ")
        v = Vehicle.objects.get()
        self.client.post(f"/ql/xe/{v.pk}/", {"type": v.type_id, "plate_raw": "30A-999.99", "customer": self.kh.pk, "verified": "on", "reason": "đọc sai"})
        v.refresh_from_db()
        self.assertEqual((v.plate_key, v.customer, bool(v.verified_at)), ("30A99999", self.kh, True))
        self.assertTrue(ActivityLog.objects.filter(entity="Vehicle", reason="đọc sai").exists())

    def test_admin_khong_sua_chung_tu(self):
        root = User.objects.create_superuser("root")
        self.assertTrue(root.employee.active)
        inv = self.ra(self.vao()).invoice
        self.client.force_login(root)
        self.assertEqual(self.client.post(f"/admin/parking/invoice/{inv.pk}/change/", {"amount": 1}).status_code, 403)
        self.assertEqual(self.client.post(f"/admin/parking/vehicle/{Vehicle.objects.get().pk}/delete/", {"post": "yes"}).status_code, 403)
        for m in ["employee", "customer", "vehicle", "parkingarea", "parkingslot", "pricingpolicy", "camera"]:
            self.assertEqual(self.client.get(f"/admin/parking/{m}/add/").status_code, 200, m)

    def test_ve_thang_tren_web(self):
        self.client.force_login(self.nv)
        data = {"customer": self.kh.pk, "plate": "30A1", "type": self.a.type_id, "start": timezone.localdate(), "months": 2}
        self.client.post("/ve-thang/", data)
        m = MonthlyPass.objects.get()
        self.assertEqual(m.invoice.amount, 3000000)
        self.assertEqual(self.client.post("/ve-thang/", data).status_code, 200)
        self.client.force_login(self.nv2)
        self.client.post(f"/hoa-don/{m.invoice.number}/", {"action": "pay", "method": "bank", "amount": 3000000, "request_key": key()})
        m.refresh_from_db()
        self.assertEqual(m.status, "active")
        self.assertContains(self.client.get(f"/ve-thang/?gia_han={m.pk}"), timezone.localtime(m.end_at).strftime("%Y-%m-%d"))

    def test_ve_qr_ho_so_va_api(self):
        self.client.force_login(self.nv)
        data = {"request_key": key(), "plate": "30A-123.45", "area": self.a.pk, "reason": "tay"}
        r = self.client.post("/xe-vao/", data, follow=True)
        s = ParkingSession.objects.get()
        self.assertContains(r, "<svg")
        self.assertContains(r, s.code)
        self.assertRedirects(self.client.post("/xe-ra/", {"plate": s.code.lower()}), f"/xe-ra/{s.pk}/")
        self.client.post(f"/xe-ra/{s.pk}/", {"action": "correct", "plate": "30A-999.99", "reason": "gõ nhầm"})
        s.refresh_from_db()
        self.assertContains(self.client.get(f"/xe/{s.vehicle_id}/"), s.code)
        d = self.client.get("/api/bai/").json()["areas"][0]
        self.assertEqual((d["opened"], len(d["slots"]), d["free"]), (1, 20, 19))
        self.assertTrue({"id", "code", "state", "label", "polygon", "camera", "at", "score"} <= set(d["slots"][0]))
        self.client.force_login(self.boss)
        self.assertEqual(self.client.get("/api/doanh-thu/").json(), {"total": 0, "days": []})

    def test_chot_ca_tren_web(self):
        self.thu(self.ra(self.vao()).invoice, now=self.now)
        self.client.force_login(self.nv)
        self.assertContains(self.client.post("/chot-ca/", {"counted": "30.000"}), "phải ghi lý do")
        self.assertContains(self.client.post("/chot-ca/", {"counted": "abc"}), "không hợp lệ")
        self.client.post("/chot-ca/", {"counted": "40.000"})
        self.assertEqual(ActivityLog.objects.get(action="chốt ca").after["chenh_lech"], 0)
        self.client.force_login(self.nv2)
        self.assertEqual(self.client.get("/chot-ca/").context["closes"].paginator.count, 0)
        self.client.force_login(self.boss)
        self.assertEqual(self.client.get("/chot-ca/").context["closes"].paginator.count, 1)
        d = self.client.get("/api/doanh-thu/").json()
        self.assertEqual((d["total"], d["days"][0]["session"]), (40000, 40000))

    def test_tao_nhieu_o_gui_lau_va_tinh_thu(self):
        self.client.force_login(self.boss)
        ParkingArea.objects.filter(pk=self.b.pk).update(capacity=25)
        data = {"area": self.b.pk, "prefix": "B", "first": 19, "count": 7}
        self.client.post("/ql/o-do/tao-nhieu/", data)
        self.assertEqual(ParkingSlot.objects.filter(area=self.b).count(), 25)
        self.assertContains(self.client.post("/ql/o-do/tao-nhieu/", {**data, "first": 30}), "Vượt sức chứa")
        self.vao("29A1", hours=30), self.vao("29A2", hours=1)
        r = self.client.get("/?lau=1")
        self.assertEqual((r.context["overdue"], [str(s.vehicle) for s in r.context["items"]]), (1, ["29A1"]))
        t = timezone.localtime().replace(hour=8, minute=0)
        q = {"type": self.a.type_id, "entry": f"{t:%Y-%m-%dT%H:%M}", "exit": f"{t + timedelta(minutes=121):%Y-%m-%dT%H:%M}"}
        self.assertEqual(self.client.get("/bang-gia/", q).context["info"]["total"], 30000)
        self.assertContains(self.client.get("/bang-gia/", {**q, "exit": q["entry"]}), "Thời lượng bằng 0")

    def test_phan_trang_giu_bo_loc(self):
        for n in range(51):
            self.vao(f"29C-{n:03d}", self.c, hours=1)
        self.client.force_login(self.nv)
        r = self.client.get("/?q=29C&trang=2")
        self.assertEqual(len(r.context["items"]), 1)
        self.assertContains(r, "?q=29C&amp;trang=1")

    def test_nf11_xoa_anh(self):
        self.client.force_login(self.nv)
        User.objects.create_superuser("root")
        lg1, lg2 = (RecognitionLog.objects.get(pk=self.doc(p).json()["log"]) for p in ("30A1", "30A2"))
        s = self.vao("30A1", recognition=lg1)
        for lg in (lg1, lg2):
            os.utime(Path(self.tmp.name) / lg.image.name, (time.time() - 40 * 86400,) * 2)
        call_command("xoa_anh", ngay=30, stdout=io.StringIO())
        s.refresh_from_db(), lg2.refresh_from_db()
        self.assertTrue(s.entry_image and (Path(self.tmp.name) / s.entry_image.name).exists())
        self.assertFalse(lg2.image)
        self.assertEqual(ActivityLog.objects.filter(action="xóa ảnh quá hạn").count(), 1)

    def test_du_lieu_mau_demo(self):
        User.objects.create_superuser("root")
        Customer.objects.all().delete()
        call_command("seed", demo=True, stdout=io.StringIO())
        self.assertEqual(ParkingSession.objects.filter(status="open").count(), 4)
        self.assertTrue(Payment.objects.exists())
