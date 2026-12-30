import calendar
import math
from datetime import timedelta
from decimal import Decimal
from secrets import token_hex

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone

from .models import (ActivityLog, Invoice, MonthlyPass, ParkingArea, ParkingSession, ParkingSlot, Payment,
                     PricingPolicy, RecognitionLog, SlotObservation, Vehicle, normalize_plate)

S = ParkingSession.Status


def new_code(prefix, now=None):
    now = timezone.localtime(now or timezone.now())
    return f"{prefix}{now:%y%m%d}-{token_hex(4).upper()}"


def log(user, action, obj, before=None, after=None, reason=""):
    object_id = getattr(obj, "number", None) or getattr(obj, "code", None) or getattr(obj, "pass_code", None) or obj.pk
    ActivityLog.objects.create(actor=user, action=action, entity=type(obj).__name__, object_id=str(object_id),
                               before=before, after=after, reason=reason[:200] or None)


def is_admin(user):
    return user.is_active and (user.is_staff or user.is_superuser)


def need_admin(user, reason):
    if not is_admin(user):
        raise ValueError("Chỉ quản trị viên được thực hiện thao tác này")
    if not reason:
        raise ValueError("Phải ghi lý do")


def policy_at(vtype, when):
    return PricingPolicy.objects.filter(Q(valid_to=None) | Q(valid_to__gt=when), type=vtype,
                                        valid_from__lte=when).order_by("-valid_from").first()


def _pass_at(vehicle, when):
    return MonthlyPass.objects.filter(vehicle=vehicle, status=MonthlyPass.Status.ACTIVE, start_at__lte=when, end_at__gt=when,
                                      invoice__payment__status="success", invoice__payment__paid_at__lte=when).first()


def find_vehicle(plate):
    key = normalize_plate(plate)
    if not key:
        return None
    return Vehicle.objects.filter(plate_key=key).first() or next(
        (v for v in Vehicle.objects.filter(plate_key=None) if normalize_plate(v.temp_code) == key), None)


def find_open_session(text):
    opened = ParkingSession.objects.filter(status__in=ParkingSession.UNFINISHED)
    return opened.filter(code__iexact=(text or "").strip()).first() or opened.filter(vehicle=find_vehicle(text)).first()


def calc_fee(policy, entry, end):
    seconds = math.ceil((end - entry).total_seconds())
    if seconds < 0:
        raise ValueError("Giờ ra trước giờ vào, không tính được phí")
    if seconds == 0:
        raise ValueError("Thời lượng bằng 0, cần xác minh trước khi hủy lượt")
    base, step = policy.base_minutes * 60, policy.step_minutes * 60
    steps = math.ceil(max(0, seconds - base) / step)
    return {
        "seconds": seconds, "minutes": math.ceil(seconds / 60), "steps": steps,
        "billed_minutes": policy.base_minutes + steps * policy.step_minutes,
        "policy": policy.pk, "valid_from": timezone.localtime(policy.valid_from).strftime("%d/%m/%Y %H:%M"),
        "base_minutes": policy.base_minutes, "base_fee": policy.base_fee,
        "step_minutes": policy.step_minutes, "step_fee": policy.step_fee,
        "total": policy.base_fee + steps * policy.step_fee,
    }


def _use_recognition(lg, session, key, reason):
    lg.session, lg.confirmed, lg.reason = session, key, reason[:200] or None
    lg.save(update_fields=["session", "confirmed", "reason"])
    if normalize_plate(lg.raw_text) != key:
        log(lg.actor, "sửa biển số", session, {"bien": lg.raw_text}, {"bien": key}, reason)


def save_recognition(user, image_name, result, camera=None):
    if camera:
        camera.last_seen = timezone.now()
        camera.save(update_fields=["last_seen"])
    return RecognitionLog.objects.create(actor=user, image=image_name, camera=camera, raw_text=result["plate"],
        score=f"{result['confidence']:.4f}", model=result["model"], elapsed_ms=result["elapsed_ms"])


def _check_reason(lg, key, reason):
    if not lg and not reason:
        raise ValueError("Không có ảnh cổng thì phải ghi lý do")
    if lg and normalize_plate(lg.raw_text) != key and not reason:
        raise ValueError("Biển số khác kết quả máy đọc thì phải ghi lý do")


@transaction.atomic
def check_in(plate, area, user, request_key, recognition=None, reason="", on_site=False, now=None):
    now, reason = now or timezone.now(), reason.strip()
    old = ParkingSession.objects.filter(request_key=request_key).first()
    if old:
        return old
    if not request_key or len(request_key) > 64:
        raise ValueError("Thiếu mã yêu cầu, hãy tải lại trang")
    plate, key = (plate or "").strip(), normalize_plate(plate)
    if len(plate) > 24 or (plate and not key):
        raise ValueError("Biển số không hợp lệ")
    vehicle = find_vehicle(key)
    if vehicle:
        old = ParkingSession.objects.filter(vehicle=vehicle, status__in=ParkingSession.UNFINISHED).first()
        if old:
            return old
    _check_reason(recognition, key, reason)

    area = ParkingArea.objects.select_related("type").get(pk=area.pk)
    if not area.active or not area.type.active:
        raise ValueError("Khu hoặc loại xe đã ngừng sử dụng")
    if vehicle and vehicle.type_id != area.type_id:
        raise ValueError(f"Khu không đúng loại xe: hồ sơ ghi {vehicle.type}")
    if area.free_count() < 1:
        raise ValueError("Khu đã đầy")
    if not on_site and camera_full(area, now):
        raise ValueError("Camera báo hết ô trống. Hãy xác minh tại bãi rồi đánh dấu trước khi nhận xe")
    policy = policy_at(area.type, now)
    if not policy:
        raise ValueError("Chưa có bảng giá đang hiệu lực cho loại xe này")

    if not vehicle:
        identity = {"plate_raw": plate, "plate_key": key} if key else {"temp_code": new_code("TAM", now)}
        vehicle = Vehicle.objects.create(type=area.type, **identity)
    monthly = _pass_at(vehicle, now)
    session = ParkingSession.objects.create(
        code=new_code("L", now), vehicle=vehicle, area=area, policy=policy, monthly_pass=monthly,
        customer=vehicle.customer if vehicle.verified_at else None,
        entry_at=now, entry_by=user, entry_plate=key or None, request_key=request_key,
        entry_image=recognition.image.name if recognition else None)
    log(user, "nhận xe", session, None, {"bien": str(vehicle), "khu": area.code}, reason)
    if recognition:
        _use_recognition(recognition, session, key, reason)
    return session


def _lock(pk):
    return ParkingSession.objects.select_for_update().select_related("vehicle", "policy", "monthly_pass").get(pk=pk)


def _close(session, user, now):
    session.status, session.exit_at, session.exit_by = S.CLOSED, now, user
    session.save()
    log(user, "cho xe ra", session)


@transaction.atomic
def request_exit(pk, user, plate, recognition=None, reason="", suspicious=False, lost_ticket=False, now=None):
    s, now, reason = _lock(pk), now or timezone.now(), reason.strip()
    if s.finished or s.status == S.AWAITING_PAYMENT:
        return s
    if s.status == S.VERIFYING:
        raise ValueError("Lượt đang chờ quản trị viên xác minh")
    key = normalize_plate(plate)
    if not key or len(key) > 24:
        raise ValueError("Nhập biển số hoặc mã xe tạm của xe đang ra")
    detail = calc_fee(s.policy, s.entry_at, now)
    expected = s.vehicle.plate_key or normalize_plate(s.vehicle.temp_code)
    verified = s.exit_plate == expected
    if not verified:
        _check_reason(recognition, key, reason)
    if lost_ticket:
        if not reason:
            raise ValueError("Khách mất vé: ghi giấy tờ đã đối chiếu vào ô lý do")
        log(user, "khách mất vé", s, None, None, reason)
    if recognition:
        s.exit_image = recognition.image.name
        _use_recognition(recognition, s, key, reason)
    if key != expected or suspicious:
        if not reason:
            raise ValueError("Thông tin không khớp: ghi lý do để chuyển quản trị viên xác minh")
        s.status, s.exit_plate = S.VERIFYING, key if key != expected else None
        s.save()
        log(user, "chuyển xác minh", s, {"bien": expected}, {"bien": key}, reason)
        return s
    s.exit_plate, s.quote_at = key, now
    if s.monthly_pass_id:
        _close(s, user, now)
        return s
    s.status = S.AWAITING_PAYMENT
    s.save()
    Invoice.objects.create(number=new_code("HD", now), session=s, issued_at=now, amount=detail["total"],
                           breakdown=detail, issuer=user)
    log(user, "chốt phí", s, None, {"tien": detail["total"]}, reason)
    return s


@transaction.atomic
def verify_session(pk, user, reason):
    need_admin(user, reason)
    s = _lock(pk)
    if s.status != S.VERIFYING:
        raise ValueError("Lượt không ở trạng thái chờ xác minh")
    before = {"bien": s.exit_plate}
    s.status, s.exit_plate = S.OPEN, s.vehicle.plate_key or normalize_plate(s.vehicle.temp_code)
    s.save()
    log(user, "đã xác minh", s, before, {"bien": s.exit_plate}, reason)
    return s


@transaction.atomic
def correct_plate(pk, user, plate, reason):
    s, key, reason = _lock(pk), normalize_plate(plate), reason.strip()
    if s.status not in (S.OPEN, S.VERIFYING):
        raise ValueError("Chỉ sửa biển số khi lượt chưa chốt phí")
    if s.status == S.VERIFYING:
        need_admin(user, reason)
    if not reason:
        raise ValueError("Phải ghi lý do sửa biển số")
    if not key or len(plate.strip()) > 24:
        raise ValueError("Biển số không hợp lệ")
    old = s.vehicle
    if key == old.plate_key:
        raise ValueError("Biển số không thay đổi")
    vehicle = Vehicle.objects.filter(plate_key=key).first() or Vehicle.objects.create(
        type=old.type, plate_key=key, plate_raw=plate.strip())
    if vehicle.type_id != old.type_id:
        raise ValueError(f"Biển số này thuộc hồ sơ {vehicle.type}, khác loại xe của lượt")
    if ParkingSession.objects.filter(vehicle=vehicle, status__in=ParkingSession.UNFINISHED).exists():
        raise ValueError("Biển số này đang có một lượt mở khác")
    s.vehicle, s.entry_plate, s.exit_plate = vehicle, key, None if s.status == S.OPEN else s.exit_plate
    s.monthly_pass = _pass_at(vehicle, s.entry_at)
    s.customer = vehicle.customer if vehicle.verified_at and vehicle.verified_at <= s.entry_at else None
    s.save()
    log(user, "sửa biển số", s, {"bien": str(old)}, {"bien": str(vehicle)}, reason)
    return s


@transaction.atomic
def requote(pk, user, now=None):
    s, now = _lock(pk), now or timezone.now()
    if s.status != S.AWAITING_PAYMENT:
        raise ValueError("Chỉ chốt lại phí khi lượt đang chờ thu")
    inv, old = s.invoice, s.invoice.amount
    inv.breakdown = calc_fee(s.policy, s.entry_at, now)
    inv.amount, s.quote_at = inv.breakdown["total"], now
    inv.save()
    s.save()
    log(user, "chốt lại phí", s, {"tien": old}, {"tien": inv.amount})
    return s


@transaction.atomic
def cancel_session(pk, user, reason):
    need_admin(user, reason)
    s = _lock(pk)
    if s.status != S.OPEN:
        raise ValueError("Chỉ hủy được lượt đang gửi")
    s.status = S.CANCELLED
    s.save()
    log(user, "hủy lượt", s, {"trang_thai": S.OPEN}, {"trang_thai": S.CANCELLED}, reason)
    return s


@transaction.atomic
def waive(pk, user, reason):
    need_admin(user, reason)
    s = _lock(pk)
    if s.status != S.AWAITING_PAYMENT:
        raise ValueError("Chỉ miễn phí khi lượt đang chờ thu")
    inv = s.invoice
    inv.status = Invoice.Status.CANCELLED
    inv.save()
    s.waiver_reason = reason[:200]
    log(user, "miễn phí", s, {"tien": inv.amount}, {"tien": 0}, reason)
    _close(s, user, timezone.now())
    return s


@transaction.atomic
def pay(invoice_pk, user, method, request_key, expected, success=True, reason="", now=None):
    now = now or timezone.now()
    if not request_key or len(request_key) > 64:
        raise ValueError("Thiếu mã yêu cầu, hãy tải lại trang")
    done = Payment.objects.filter(request_key=request_key).select_related("invoice").first()
    if done:
        if done.invoice_id != invoice_pk:
            raise ValueError("Mã yêu cầu đã dùng cho hóa đơn khác")
        return done.invoice
    inv = Invoice.objects.select_for_update().get(pk=invoice_pk)
    if inv.status == Invoice.Status.PAID:
        return inv
    if inv.status == Invoice.Status.CANCELLED:
        raise ValueError("Hóa đơn đã hủy")
    if method not in Payment.Method.values:
        raise ValueError("Hình thức thu không hợp lệ")
    if expected != inv.amount:
        raise ValueError("Số tiền vừa thay đổi, hãy kiểm tra lại")
    if not success and not reason.strip():
        raise ValueError("Ghi lý do thu thất bại")
    Payment.objects.create(invoice=inv, amount=inv.amount, method=method, request_key=request_key, cashier=user,
                           status=Payment.Status.SUCCESS if success else Payment.Status.FAILED,
                           paid_at=now if success else None)
    if not success:
        log(user, "thu thất bại", inv, None, {"tien": inv.amount}, reason)
        return inv
    inv.status = Invoice.Status.PAID
    inv.save()
    log(user, "thu tiền", inv, None, {"tien": inv.amount, "hinh_thuc": method})
    if inv.session_id:
        _close(_lock(inv.session_id), user, now)
    else:
        MonthlyPass.objects.filter(pk=inv.monthly_pass_id, status=MonthlyPass.Status.PENDING).update(
            status=MonthlyPass.Status.ACTIVE)
    return inv


def paid():
    return Payment.objects.filter(status=Payment.Status.SUCCESS)


def revenue_by_day(payments):
    return list(payments.order_by().annotate(day=TruncDate("paid_at")).values("day").annotate(
        n=Count("id"), session=Sum("amount", filter=Q(invoice__session__isnull=False), default=0),
        monthly=Sum("amount", filter=Q(invoice__monthly_pass__isnull=False), default=0), total=Sum("amount")).order_by("-day"))


def last_close(user):
    return ActivityLog.objects.filter(actor=user, action="chốt ca").first()


def shift_summary(user, now=None):
    now, last = now or timezone.now(), last_close(user)
    items = paid().filter(cashier=user, paid_at__lte=now)
    if last:
        items = items.filter(paid_at__gt=last.after["den"])
    total = lambda method: items.filter(method=method).aggregate(t=Sum("amount"))["t"] or 0
    return {"since": last.created_at if last else None, "items": items, "count": items.count(),
            "cash": total("cash"), "bank": total("bank")}


@transaction.atomic
def close_shift(user, counted, reason="", now=None):
    now, reason = now or timezone.now(), reason.strip()
    x = shift_summary(user, now)
    if counted < 0:
        raise ValueError("Tiền đếm được không được âm")
    if counted != x["cash"] and not reason:
        raise ValueError(f"Lệch {counted - x['cash']:+,} đ so với sổ: phải ghi lý do".replace(",", "."))
    if not x["count"] and not counted:
        raise ValueError("Ca này chưa có khoản thu nào để chốt")
    log(user, "chốt ca", user.employee, {"tien_mat_so": x["cash"], "chuyen_khoan": x["bank"], "so_giao_dich": x["count"]},
        {"tien_mat_dem": counted, "chenh_lech": counted - x["cash"], "den": now.isoformat()}, reason)
    return counted - x["cash"]


def add_months(when, months):
    when = timezone.localtime(when)
    total = when.year * 12 + when.month - 1 + months
    year, month = divmod(total, 12)
    day = min(when.day, calendar.monthrange(year, month + 1)[1])
    return when.replace(year=year, month=month + 1, day=day)


@transaction.atomic
def issue_pass(customer, plate, vtype, start, months, user, now=None):
    now, key = now or timezone.now(), normalize_plate(plate)
    if not key or len(plate) > 24:
        raise ValueError("Biển số không hợp lệ")
    if not 1 <= months <= 12:
        raise ValueError("Số tháng phải từ 1 đến 12")
    if timezone.localtime(start).date() < timezone.localtime(now).date():
        raise ValueError("Ngày bắt đầu không được ở quá khứ")
    end = add_months(start, months)
    vehicle = Vehicle.objects.filter(plate_key=key).first()
    if not vehicle:
        vehicle = Vehicle.objects.create(plate_key=key, plate_raw=plate.strip(), type=vtype)
    if vehicle.type_id != vtype.pk:
        raise ValueError(f"Sai loại xe: hồ sơ ghi {vehicle.type}")
    if vehicle.customer_id is None:
        vehicle.customer, vehicle.verified_at = customer, now
        vehicle.save()
        log(user, "liên kết xe", vehicle, None, {"khach": customer.code})
    elif vehicle.customer_id != customer.pk:
        raise ValueError("Xe đang thuộc hồ sơ khách hàng khác")
    clash = MonthlyPass.objects.filter(vehicle=vehicle, start_at__lt=end, end_at__gt=start).exclude(
        status=MonthlyPass.Status.CANCELLED).first()
    if clash:
        raise ValueError(f"Kỳ vé chồng với vé {clash.pass_code} (hết hạn {timezone.localtime(clash.end_at):%d/%m/%Y})")
    policy = policy_at(vtype, now)
    if not policy or not vtype.active:
        raise ValueError("Loại xe đã ngừng dùng hoặc chưa có bảng giá")
    m = MonthlyPass.objects.create(vehicle=vehicle, customer=customer, policy=policy, start_at=start, end_at=end,
                                   pass_code=new_code("VT", now))
    amount = policy.monthly_fee * months
    Invoice.objects.create(number=new_code("HD", now), monthly_pass=m, issued_at=now, amount=amount, issuer=user,
                           breakdown={"policy": policy.pk, "monthly_fee": policy.monthly_fee, "months": months, "total": amount})
    log(user, "tạo vé tháng", m, None, {"bien": str(vehicle), "tien": amount})
    return m


@transaction.atomic
def set_pass(pk, user, action, reason):
    need_admin(user, reason)
    P = MonthlyPass.Status
    m = MonthlyPass.objects.select_for_update().get(pk=pk)
    moves = {"lock": (P.ACTIVE, P.LOCKED, "khóa vé"), "unlock": (P.LOCKED, P.ACTIVE, "mở khóa vé"),
             "cancel": (P.PENDING, P.CANCELLED, "hủy vé")}
    if action not in moves or m.status != moves[action][0]:
        raise ValueError("Trạng thái vé không cho phép thao tác này")
    old, m.status, name = moves[action]
    m.save()
    if action == "cancel":
        Invoice.objects.filter(monthly_pass=m, status=Invoice.Status.UNPAID).update(status=Invoice.Status.CANCELLED)
    log(user, name, m, {"trang_thai": old}, {"trang_thai": m.status}, reason)
    return m


SLOT_LABELS = {"free": "Trống", "occupied": "Có xe", "checking": "Đang kiểm tra", "unknown": "Chưa rõ",
               "maintenance": "Bảo trì"}


def classify_ratio(r):
    if r >= settings.SLOT_OCCUPIED_RATIO:
        return "occupied"
    return "free" if r <= settings.SLOT_FREE_RATIO else "unknown"


@transaction.atomic
def record_slots(camera, results, observed_at=None, model="không rõ"):
    observed_at = observed_at or timezone.now()
    slots = {s.pk: s for s in ParkingSlot.objects.filter(camera=camera)}
    rows = []
    for r in results:
        slot, ratio = slots.get(r["slot_id"]), r.get("ratio")
        if not slot:
            raise ValueError(f"Ô {r['slot_id']} không thuộc camera {camera}")
        state = r["state"] if ratio is None else classify_ratio(ratio)
        if state not in SlotObservation.State.values:
            raise ValueError(f"Trạng thái ô không hợp lệ: {state}")
        score = r.get("confidence") if ratio is None else ratio
        rows.append(SlotObservation(slot=slot, camera=camera, observed_at=observed_at, state=state, model=model[:64],
                                    score=None if score is None else Decimal(f"{score:.4f}"), zone_version=slot.zone_version))
    SlotObservation.objects.bulk_create(rows)
    camera.last_seen = observed_at
    camera.save(update_fields=["last_seen"])


def slot_states(slots, now=None):
    now, fresh, need = now or timezone.now(), timedelta(seconds=settings.SLOT_FRESH_SECONDS), settings.SLOT_STABLE_FRAMES
    slots, seen = list(slots), {}
    recent = SlotObservation.objects.filter(slot__in=slots, observed_at__lte=now, observed_at__gt=now - fresh * need)
    for o in recent.select_related("camera"):
        seen.setdefault(o.slot_id, []).append(o)
    result = []
    for slot in slots:
        last = [o for o in seen.get(slot.pk, []) if o.zone_version == slot.zone_version][:need]
        if slot.maintenance:
            state = "maintenance"
        elif not last or now - last[0].observed_at > fresh or last[0].state == "unknown":
            state = "unknown"
        elif len(last) < need or any(o.state != last[0].state for o in last) or any(
                a.observed_at - b.observed_at > fresh for a, b in zip(last, last[1:])):
            state = "checking"
        else:
            state = last[0].state
        result.append((slot, state, last[0] if last else None))
    return result


def camera_full(area, now=None):
    if area.mode != ParkingArea.Mode.SLOT:
        return False
    states = [s for _, s, _ in slot_states(area.parkingslot_set.all(), now) if s != "maintenance"]
    return bool(states) and all(s == "occupied" for s in states)


def area_summary(area, now=None):
    slots = slot_states(area.parkingslot_set.all(), now) if area.mode == ParkingArea.Mode.SLOT else []
    counts = {k: sum(s == k for _, s, _ in slots) for k in SLOT_LABELS}
    opened = area.open_count()
    return {"area": area, "slots": slots, "counts": counts, "opened": opened, "free": area.free_count(),
            "working": area.capacity - area.maintenance_count(), "diff": opened - counts["occupied"]}
