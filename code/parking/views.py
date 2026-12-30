from datetime import date, datetime, time as clock, timedelta
from pathlib import Path
from uuid import uuid4

import segno
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.files.storage import default_storage
from django.core.paginator import Paginator
from django.db import DatabaseError
from django.db.models import Q, Sum
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.views.static import serve
from openpyxl import Workbook
from PIL import Image, UnidentifiedImageError

from . import ai_gateway, services
from .forms import EntryForm, ExitForm, FeeForm, PassForm
from .models import (ActivityLog, Camera, Customer, Invoice, MonthlyPass, ParkingArea, ParkingSession, Payment, PricingPolicy,
                     RecognitionLog, Vehicle, normalize_plate)
from .permissions import customer_of, customer_only, is_manager, is_operator, member_only, staff_only


def day(value):
    try:
        return date.fromisoformat(value or "")
    except ValueError:
        return None


def between(items, field, g):
    if d := day(g.get("tu")):
        items = items.filter(**{f"{field}__date__gte": d})
    if d := day(g.get("den")):
        items = items.filter(**{f"{field}__date__lte": d})
    return items


def local(t):
    return timezone.localtime(t).strftime("%d/%m/%Y %H:%M") if t else ""


def excel(name, head, rows, g):
    wb = Workbook()
    used = [f"{label}: {g[k]}" for k, label in [("q", "Tìm"), ("tt", "Trạng thái"), ("tu", "Từ"), ("den", "Đến")] if g.get(k)]
    wb.active.append(["Bộ lọc", "; ".join(used) or "Không"])
    wb.active.append(head)
    for row in rows:
        wb.active.append(row)
    res = HttpResponse(content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    res["Content-Disposition"] = f'attachment; filename="{name}.xlsx"'
    wb.save(res)
    return res


def paginate(request, items, size=50):
    return Paginator(items, size).get_page(request.GET.get("trang"))


def money(value):
    text = (value or "").replace(".", "").replace(",", "").replace(" ", "")
    if not text.isdigit() or len(text) > 12:
        raise ValueError("Số tiền không hợp lệ")
    return int(text)


def save_image(f):
    ext = Path(f.name).suffix.lower()
    if ext not in (".jpg", ".jpeg", ".png") or f.size > 5_000_000:
        raise ValueError("Chỉ nhận ảnh JPG hoặc PNG dưới 5 MB")
    try:
        Image.open(f).verify()
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError):
        raise ValueError("Tệp không phải ảnh hợp lệ")
    f.seek(0)
    return default_storage.save(f"uploads/{uuid4().hex}{ext}", f)


def pending_log(request, pk):
    return RecognitionLog.objects.filter(pk=pk, actor=request.user, session=None).first() if pk else None


CONFLICT = "Dữ liệu vừa thay đổi do thao tác khác. Hãy tải lại và kiểm tra trước khi thử lại"


@login_required
def home(request):
    if not is_operator(request.user):
        if customer_of(request.user):
            return redirect("cua_toi")
        raise PermissionDenied
    g = request.GET
    items = ParkingSession.objects.select_related("vehicle", "area", "invoice")
    if q := g.get("q", "").strip():
        items = items.filter(Q(code__icontains=q) | Q(vehicle__temp_code__icontains=q)
                             | (Q(vehicle__plate_key__contains=normalize_plate(q)) if normalize_plate(q) else Q()))
    items = between(items, "entry_at", g)
    if g.get("tt") in ParkingSession.Status.values:
        items = items.filter(status=g["tt"])
    long_ago = timezone.now() - timedelta(hours=settings.LONG_STAY_HOURS)
    overdue = ParkingSession.objects.filter(status__in=ParkingSession.UNFINISHED, entry_at__lt=long_ago)
    if "lau" in g:
        items = items.filter(pk__in=overdue)
    if "xuat" in g:
        rows = [[s.code, str(s.vehicle), s.area.code, local(s.entry_at), local(s.exit_at), s.get_status_display(), s.fee] for s in items]
        return excel("luot-gui", ["Mã lượt", "Biển số", "Khu", "Vào", "Ra", "Trạng thái", "Phí"], rows, g)
    paid = Payment.objects.filter(status=Payment.Status.SUCCESS, paid_at__date=timezone.localdate())
    if not is_manager(request.user):
        paid = paid.filter(cashier=request.user)
    soon = timezone.now() + timedelta(days=7)
    return render(request, "home.html", {
        "items": paginate(request, items), "statuses": ParkingSession.Status.choices,
        "overdue": overdue.count(), "long_ago": long_ago, "long_hours": settings.LONG_STAY_HOURS,
        "areas": ParkingArea.objects.filter(active=True).select_related("type"),
        "today": paid.aggregate(t=Sum("amount"))["t"] or 0,
        "inside": ParkingSession.objects.filter(status__in=ParkingSession.UNFINISHED).count(),
        "verifying": ParkingSession.objects.filter(status=ParkingSession.Status.VERIFYING).count(),
        "expiring": MonthlyPass.objects.filter(status="active", end_at__gt=timezone.now(), end_at__lte=soon).select_related("vehicle").order_by("end_at")})


@staff_only
@require_POST
def doc_bien(request):
    try:
        if "image" not in request.FILES:
            raise ValueError("Chưa chọn ảnh")
        name = save_image(request.FILES["image"])
    except ValueError as e:
        return JsonResponse({"error": str(e)}, status=400)
    r = ai_gateway.read_plate(default_storage.path(name))
    role = "exit" if request.POST.get("role") == "exit" else "entry"
    lg = services.save_recognition(request.user, name, r, Camera.objects.filter(role=role, active=True).first())
    return JsonResponse({"log": lg.pk, "image": lg.image.url, "plate": lg.raw_text, "score": float(lg.score),
                         "bbox": r["bbox"], "elapsed_ms": r["elapsed_ms"], "failed": bool(r["error"])})


@staff_only
def xe_vao(request):
    form = EntryForm(request.POST or None, initial={"request_key": uuid4().hex})
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            s = services.check_in(d["plate"], d["area"], request.user, d["request_key"], pending_log(request, d["log"]),
                                  d["reason"], d["on_site"])
        except ValueError as e:
            messages.error(request, str(e))
        except DatabaseError:
            s = ParkingSession.objects.filter(request_key=d["request_key"]).first() or services.find_open_session(d["plate"])
            if s:
                return redirect("xe_ra", s.pk)
            messages.error(request, CONFLICT)
        else:
            if s.request_key == d["request_key"]:
                messages.success(request, f"Đã nhận xe {s.vehicle}. Mã lượt {s.code}")
                return redirect("ve_gui", s.pk)
            else:
                messages.warning(request, f"Xe {s.vehicle} đã có lượt đang mở, không tạo lượt mới")
            return redirect("xe_ra", s.pk)
    return render(request, "entry.html", {"form": form})


@staff_only
def ve_gui(request, pk):
    s = get_object_or_404(ParkingSession.objects.select_related("vehicle__type", "area", "policy", "monthly_pass"), pk=pk)
    return render(request, "ve_gui.html", {"s": s, "qr": segno.make(s.code, micro=False).svg_inline(scale=5, border=2)})


@staff_only
def tim_xe_ra(request):
    if request.method == "POST":
        s = services.find_open_session(request.POST.get("plate"))
        if s:
            lg = pending_log(request, request.POST.get("log") if request.POST.get("log", "").isdigit() else None)
            return redirect(f"/xe-ra/{s.pk}/" + (f"?log={lg.pk}" if lg else ""))
        messages.error(request, "Không có lượt đang mở phù hợp. Hãy tra cứu trong danh sách lượt gửi")
    return render(request, "tim_xe_ra.html")


@staff_only
def xe_ra(request, pk):
    s = get_object_or_404(ParkingSession.objects.select_related("vehicle", "area", "policy", "monthly_pass"), pk=pk)
    lg = pending_log(request, request.GET.get("log") if request.GET.get("log", "").isdigit() else None)
    initial = {"plate": s.exit_plate or (lg.raw_text if lg else ""), "log": lg.pk if lg else None}
    form = ExitForm(initial=initial)
    if request.method == "POST":
        p, reason = request.POST, request.POST.get("reason", "").strip()
        action = p.get("action")
        try:
            if action == "exit":
                form = ExitForm(p)
                if not form.is_valid():
                    raise ValueError("Kiểm tra lại biển số và lý do")
                d = form.cleaned_data
                s = services.request_exit(pk, request.user, d["plate"], pending_log(request, d["log"]), d["reason"],
                                          d["suspicious"], d["lost_ticket"])
            elif action in ("pay", "fail"):
                services.pay(s.invoice.pk, request.user, p.get("method"), p.get("request_key"), money(p.get("amount")),
                             action == "pay", reason)
            elif action == "requote":
                services.requote(pk, request.user)
            elif action == "verify":
                services.verify_session(pk, request.user, reason)
            elif action == "correct":
                services.correct_plate(pk, request.user, p.get("plate", ""), reason)
                messages.success(request, "Đã sửa biển số của lượt")
            elif action == "waive":
                services.waive(pk, request.user, reason)
            elif action == "cancel":
                services.cancel_session(pk, request.user, reason)
            else:
                raise ValueError("Thao tác không hợp lệ")
            return redirect("xe_ra", pk)
        except ValueError as e:
            messages.error(request, str(e))
        except (DatabaseError, Invoice.DoesNotExist):
            messages.error(request, CONFLICT)
            return redirect("xe_ra", pk)
    s = ParkingSession.objects.select_related("vehicle", "area", "policy", "monthly_pass", "invoice").get(pk=pk)
    invoice = getattr(s, "invoice", None)
    preview = None
    if s.status == s.Status.OPEN:
        try:
            preview = services.calc_fee(s.policy, s.entry_at, timezone.now())
        except ValueError:
            pass
    return render(request, "xe_ra.html", {
        "s": s, "form": form, "invoice": invoice, "info": invoice.breakdown if invoice else preview, "lg": lg,
        "request_key": uuid4().hex, "methods": Payment.Method.choices,
        "payments": invoice.payment_set.select_related("cashier") if invoice else [],
        "readings": s.recognitionlog_set.order_by("pk"),
        "logs": ActivityLog.objects.filter(entity="ParkingSession", object_id=s.code).select_related("actor").order_by("pk")})


@staff_only
def ve_thang(request):
    initial = {"start": timezone.localdate()}
    if old := MonthlyPass.objects.filter(pk=request.GET.get("gia_han") if request.GET.get("gia_han", "").isdigit() else None).select_related("vehicle").first():
        initial = {"customer": old.customer_id, "plate": old.vehicle.plate_raw, "type": old.vehicle.type_id,
                   "start": max(timezone.localdate(), timezone.localtime(old.end_at).date())}
    form = PassForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            m = services.issue_pass(d["customer"], d["plate"], d["type"],
                                    timezone.make_aware(datetime.combine(d["start"], clock.min)), d["months"], request.user)
            messages.success(request, f"Đã tạo vé {m.pass_code}, chờ thu tiền")
            return redirect("hoa_don_ct", m.invoice.number)
        except ValueError as e:
            messages.error(request, str(e))
        except DatabaseError:
            messages.error(request, CONFLICT)
    passes = MonthlyPass.objects.select_related("vehicle", "customer", "invoice")
    if q := request.GET.get("q", "").strip():
        passes = passes.filter(Q(pass_code__icontains=q) | Q(customer__name__icontains=q) | Q(customer__code__icontains=q)
                               | (Q(vehicle__plate_key__contains=normalize_plate(q)) if normalize_plate(q) else Q()))
    return render(request, "ve_thang.html", {"form": form, "now": timezone.now(),
        "prices": [p for p in PricingPolicy.objects.select_related("type") if p.valid_from <= timezone.now() and (not p.valid_to or p.valid_to > timezone.now())],
        "items": paginate(request, passes)})


@staff_only
@require_POST
def ve_thang_doi(request, pk):
    try:
        services.set_pass(get_object_or_404(MonthlyPass, pk=pk).pk, request.user, request.POST.get("action"),
                          request.POST.get("reason", "").strip())
        messages.success(request, "Đã cập nhật vé")
    except ValueError as e:
        messages.error(request, str(e))
    return redirect("ve_thang")


def visible_invoices(user):
    items = Invoice.objects.select_related("session__vehicle", "monthly_pass__vehicle", "issuer")
    if is_manager(user):
        return items
    if is_operator(user):
        return items.filter(Q(issuer=user) | Q(pk__in=Payment.objects.filter(cashier=user).values("invoice")))
    c = customer_of(user)
    if not c or not c.verified_at:
        return items.none()
    return items.filter(Q(session__customer=c) | Q(monthly_pass__customer=c))


@staff_only
def hoa_don(request):
    g = request.GET
    items = between(visible_invoices(request.user), "issued_at", g)
    if q := g.get("q", "").strip():
        key = normalize_plate(q)
        cond = Q(number__icontains=q) | Q(session__code__icontains=q) | Q(monthly_pass__pass_code__icontains=q)
        if key:
            cond |= Q(session__vehicle__plate_key__contains=key) | Q(monthly_pass__vehicle__plate_key__contains=key)
        items = items.filter(cond)
    if g.get("tt") in Invoice.Status.values:
        items = items.filter(status=g["tt"])
    total = items.filter(status=Invoice.Status.PAID).aggregate(t=Sum("amount"))["t"] or 0
    if "xuat" in g:
        rows = [[i.number, "Lượt gửi" if i.session_id else "Vé tháng", str(i.source), str(i.source.vehicle), local(i.issued_at),
                 i.amount, i.get_status_display(), i.issuer.username] for i in items]
        rows.append(["Tổng đã thu", "", "", "", "", total])
        return excel("hoa-don", ["Số", "Loại", "Nguồn", "Biển số", "Lập lúc", "Số tiền", "Trạng thái", "Người lập"], rows, g)
    return render(request, "hoa_don.html", {"items": paginate(request, items), "total": total, "statuses": Invoice.Status.choices})


@member_only
def hoa_don_ct(request, number):
    inv = get_object_or_404(Invoice.objects.select_related("session__vehicle", "monthly_pass__vehicle", "monthly_pass__customer"), number=number)
    can_collect = is_operator(request.user) and inv.monthly_pass_id and inv.status == Invoice.Status.UNPAID
    if not can_collect and not visible_invoices(request.user).filter(pk=inv.pk).exists():
        raise PermissionDenied
    if request.method == "POST":
        if not is_operator(request.user):
            raise PermissionDenied
        p = request.POST
        try:
            if not inv.monthly_pass_id:
                raise ValueError("Phí lượt được thu tại phiếu xe ra")
            services.pay(inv.pk, request.user, p.get("method"), p.get("request_key"), money(p.get("amount")),
                         p.get("action") == "pay", p.get("reason", ""))
        except ValueError as e:
            messages.error(request, str(e))
        except DatabaseError:
            messages.error(request, CONFLICT)
        return redirect("hoa_don_ct", number)
    return render(request, "hoa_don_ct.html", {"i": inv, "can_collect": can_collect, "request_key": uuid4().hex,
        "methods": Payment.Method.choices, "payments": inv.payment_set.select_related("cashier")})


@staff_only
def chot_ca(request):
    if request.method == "POST":
        try:
            diff = services.close_shift(request.user, money(request.POST.get("counted")), request.POST.get("reason", ""))
            messages.success(request, "Đã chốt ca, tiền khớp sổ" if not diff else "Đã chốt ca và ghi nhận chênh lệch")
            return redirect("chot_ca")
        except ValueError as e:
            messages.error(request, str(e))
    closes = ActivityLog.objects.filter(action="chốt ca").select_related("actor__employee")
    if not is_manager(request.user):
        closes = closes.filter(actor=request.user)
    x = services.shift_summary(request.user)
    return render(request, "chot_ca.html", {**x, "items": x["items"].select_related("invoice")[:200], "closes": paginate(request, closes, 20)})


@customer_only
def cua_toi(request):
    c = request.user.customer
    ok = bool(c.verified_at)
    return render(request, "cua_toi.html", {"c": c, "now": timezone.now(),
        "items": c.parkingsession_set.select_related("vehicle", "area", "invoice")[:200] if ok else [],
        "passes": c.monthlypass_set.select_related("vehicle", "invoice") if ok else [],
        "vehicles": c.vehicle_set.filter(verified_at__isnull=False).select_related("type") if ok else []})


@staff_only
def ho_so_xe(request, pk):
    v = get_object_or_404(Vehicle.objects.select_related("type", "customer"), pk=pk)
    return render(request, "ho_so_xe.html", {"v": v, "now": timezone.now(),
        "passes": v.monthlypass_set.select_related("invoice", "customer"),
        "items": paginate(request, v.parkingsession_set.select_related("area", "invoice"))})


@staff_only
def ho_so_khach(request, pk):
    c = get_object_or_404(Customer.objects.select_related("user"), pk=pk)
    return render(request, "ho_so_khach.html", {"c": c, "now": timezone.now(), "vehicles": c.vehicle_set.select_related("type"),
        "passes": c.monthlypass_set.select_related("vehicle", "invoice"),
        "items": paginate(request, c.parkingsession_set.select_related("vehicle", "area", "invoice"))})


@member_only
def bang_gia(request):
    now, form, detail = timezone.now(), FeeForm(request.GET if "type" in request.GET else None), None
    if form.is_bound and form.is_valid():
        d = form.cleaned_data
        policy = services.policy_at(d["type"], d["entry"])
        try:
            if not policy:
                raise ValueError("Chưa có bảng giá áp dụng tại giờ vào đã chọn")
            detail = services.calc_fee(policy, d["entry"], d["exit"])
        except ValueError as e:
            form.add_error(None, str(e))
    return render(request, "bang_gia.html", {"form": form, "info": detail, "items": PricingPolicy.objects.filter(
        Q(valid_to=None) | Q(valid_to__gt=now), valid_from__lte=now, type__active=True).select_related("type")})


@member_only
def ho_so(request):
    owner = getattr(request.user, "employee", None) or request.user.customer
    if request.method == "POST":
        old, owner.phone = owner.phone, request.POST.get("phone", "").strip()[:20] or None
        owner.save(update_fields=["phone"])
        services.log(request.user, "sửa hồ sơ", owner, {"dien_thoai": old}, {"dien_thoai": owner.phone})
        messages.success(request, "Đã lưu")
        return redirect("ho_so")
    return render(request, "ho_so.html", {"owner": owner})


@staff_only
def anh(request, path):
    return serve(request, path, document_root=settings.MEDIA_ROOT)
