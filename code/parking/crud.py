from django import forms
from django.contrib import messages
from django.contrib.auth.forms import UserCreationForm
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.timezone import localtime
from django.views.decorators.http import require_POST

from .forms import DATETIME, LABELS, SlotBatchForm, StaffEditForm, StaffForm
from .models import (ActivityLog, Camera, Customer, Employee, ParkingArea, ParkingSlot, PricingPolicy, Vehicle,
                     VehicleType, normalize_plate)
from .permissions import admin_only, is_manager, staff_only
from .services import SLOT_LABELS, log, slot_states
from .views import paginate

PAGES = {
    "xe": (Vehicle, "Phương tiện", ["type", "plate_raw", "customer", "color"], ["temp_code", "verified_at"],
           ["plate_key", "temp_code", "customer__name"], False),
    "khach": (Customer, "Khách hàng", ["code", "name", "phone"], ["user", "verified_at"], ["code", "phone", "name"], False),
    "loai-xe": (VehicleType, "Loại xe", ["code", "name", "active"], [], ["code", "name"], True),
    "khu": (ParkingArea, "Khu vực", ["code", "type", "capacity", "mode", "active"], [], ["code"], True),
    "o-do": (ParkingSlot, "Ô đỗ", ["area", "code", "camera", "maintenance", "polygon"], ["zone_version"], ["code", "area__code"], True),
    "bang-gia": (PricingPolicy, "Bảng giá", ["type", "valid_from", "valid_to", "base_minutes", "base_fee", "step_minutes",
                 "step_fee", "monthly_fee"], [], ["type__name"], True),
    "camera": (Camera, "Camera", ["code", "role", "area", "source_ref", "active"], ["last_seen"], ["code"], True),
}


def page(request, key, edit=False):
    if key not in PAGES:
        raise Http404
    if edit and PAGES[key][5] and not is_manager(request.user):
        raise PermissionDenied
    return PAGES[key]


def show(obj, field):
    if hasattr(obj, f"get_{field}_display"):
        return getattr(obj, f"get_{field}_display")()
    value = getattr(obj, field)
    if isinstance(value, bool):
        return "Có" if value else "Không"
    if value in (None, ""):
        return "-"
    if hasattr(value, "hour"):
        return localtime(value).strftime("%d/%m/%Y %H:%M")
    return str(value)


@staff_only
def danh_sach(request, key):
    model, title, fields, extra, search, _ = page(request, key)
    items, q = model.objects.order_by("-pk"), request.GET.get("q", "").strip()
    if q:
        cond = Q()
        for f in search:
            value = normalize_plate(q) if f == "plate_key" else q
            if value:
                cond |= Q(**{f"{f}__icontains": value})
        items = items.filter(cond)
    can_edit = is_manager(request.user) or not PAGES[key][5]
    columns, trang = fields + extra, paginate(request, items)
    heads, rows = [LABELS[f] for f in columns], [(o, [show(o, f) for f in columns]) for o in trang]
    if model is ParkingSlot:
        i, states = columns.index("polygon"), {s.pk: SLOT_LABELS[x] for s, x, _ in slot_states(trang)}
        heads = heads[:i] + ["Khai báo vùng"] + heads[i + 1:] + ["Trạng thái"]
        rows = [(o, c[:i] + ["Có" if o.polygon else "Chưa"] + c[i + 1:] + [states[o.pk]]) for o, c in rows]
    return render(request, "list.html", {
        "key": key, "title": title, "heads": heads, "q": q, "searchable": True, "rows": rows, "items": trang,
        "detail": {"xe": "ho_so_xe", "khach": "ho_so_khach"}.get(key),
        "can_add": can_edit, "editable": can_edit and model is not PricingPolicy})


@staff_only
@transaction.atomic
def sua(request, key, pk=None):
    model, title, fields, _, _, _ = page(request, key, edit=True)
    if pk and model is PricingPolicy:
        raise PermissionDenied
    obj = get_object_or_404(model, pk=pk) if pk else None
    before = {f: show(obj, f) for f in fields} if obj else None
    old_customer = getattr(obj, "customer_id", None)
    Form = forms.modelform_factory(model, fields=fields, labels=LABELS,
                                   widgets={"valid_from": DATETIME, "valid_to": DATETIME} if model is PricingPolicy else None)
    form = Form(request.POST or None, instance=obj)
    if "type" in form.fields:
        current = obj.type_id if obj else None
        form.fields["type"].queryset = VehicleType.objects.filter(Q(active=True) | Q(pk=current))
    if hasattr(model, "verified_at"):
        form.fields["verified"] = forms.BooleanField(required=False, initial=bool(obj and obj.verified_at),
            label="Đã xác minh khách là chủ xe" if model is Vehicle else "Đã xác minh khách hàng")
    if pk:
        form.fields["reason"] = forms.CharField(label="Lý do sửa", max_length=200)
    if request.method == "POST" and form.is_valid():
        o = form.save(commit=False)
        if "verified" in form.cleaned_data:
            keep = o.verified_at if model is not Vehicle or old_customer == o.customer_id else None
            confirmed = form.cleaned_data["verified"] and (model is not Vehicle or o.customer_id)
            o.verified_at = (keep or timezone.now()) if confirmed else None
        o.save()
        log(request.user, "sửa" if pk else "thêm", o, before, {f: show(o, f) for f in fields}, form.cleaned_data.get("reason", ""))
        messages.success(request, "Đã lưu")
        return redirect("danh_sach", key)
    return render(request, "form.html", {"form": form, "title": f"{'Sửa' if pk else 'Thêm'}: {title}"})


@admin_only
@transaction.atomic
def tao_nhieu_o(request):
    form = SlotBatchForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        codes = [f"{d['prefix'].strip()}{n:02d}" for n in range(d["first"], d["first"] + d["count"])]
        existing = set(ParkingSlot.objects.filter(area=d["area"], code__in=codes).values_list("code", flat=True))
        new = [c for c in codes if c not in existing]
        if ParkingSlot.objects.filter(area=d["area"]).count() + len(new) > d["area"].capacity:
            form.add_error("count", f"Vượt sức chứa {d['area'].capacity} của khu")
        else:
            ParkingSlot.objects.bulk_create([ParkingSlot(area=d["area"], code=c, camera=d["camera"]) for c in new])
            log(request.user, "tạo nhiều ô", d["area"], None, {"o": new})
            messages.success(request, f"Đã tạo {len(new)} ô" + (f", bỏ qua {len(existing)} ô đã có" if existing else ""))
            return redirect("danh_sach", "o-do")
    return render(request, "form.html", {"form": form, "title": "Tạo nhiều ô đỗ"})


def _toggle_account(request, owner, user):
    user.is_active = not user.is_active
    user.save(update_fields=["is_active"])
    log(request.user, "mở tài khoản" if user.is_active else "khóa tài khoản", owner)


@admin_only
@transaction.atomic
def nhan_vien(request):
    if "toggle" in request.POST:
        e = get_object_or_404(Employee, pk=request.POST["toggle"])
        if e.user == request.user:
            messages.error(request, "Không thể tự khóa tài khoản đang dùng")
        else:
            _toggle_account(request, e, e.user)
            e.active = e.user.is_active
            e.save()
        return redirect("nhan_vien")
    form = StaffForm(request.POST or None)
    if form.is_valid():
        d = form.cleaned_data
        u = form.save(commit=False)
        u.is_staff = d["is_admin"]
        u.save()
        e = Employee.objects.create(user=u, code=d["code"], name=d["name"], phone=d["phone"] or None)
        log(request.user, "thêm", e, None, {"tai_khoan": u.username, "quan_tri": u.is_staff})
        return redirect("nhan_vien")
    return render(request, "nhan_vien.html", {"form": form, "items": Employee.objects.select_related("user").order_by("code")})


@admin_only
@transaction.atomic
def sua_nhan_vien(request, pk):
    e = get_object_or_404(Employee, pk=pk)
    before = {"ten": e.name, "dien_thoai": e.phone, "quan_tri": e.user.is_staff}
    form = StaffEditForm(request.POST or None, instance=e, initial={"is_admin": e.user.is_staff})
    if e.user == request.user or e.user.is_superuser:
        del form.fields["is_admin"]
    if form.is_valid():
        form.save()
        if "is_admin" in form.cleaned_data:
            e.user.is_staff = form.cleaned_data["is_admin"]
            e.user.save(update_fields=["is_staff"])
        log(request.user, "sửa", e, before, {"ten": e.name, "dien_thoai": e.phone, "quan_tri": e.user.is_staff},
            form.cleaned_data["reason"])
        return redirect("nhan_vien")
    return render(request, "form.html", {"form": form, "title": f"Sửa nhân viên {e.code}"})


@admin_only
@transaction.atomic
def tk_khach(request, pk):
    c = get_object_or_404(Customer, pk=pk, user=None)
    form = UserCreationForm(request.POST or None)
    if form.is_valid():
        c.user = form.save()
        c.verified_at = c.verified_at or timezone.now()
        c.save()
        log(request.user, "cấp tài khoản", c)
        return redirect("danh_sach", "khach")
    return render(request, "form.html", {"form": form, "title": f"Tài khoản cho {c.name}"})


@admin_only
@require_POST
@transaction.atomic
def khoa_khach(request, pk):
    c = get_object_or_404(Customer, pk=pk, user__isnull=False)
    _toggle_account(request, c, c.user)
    return redirect("danh_sach", "khach")


@admin_only
def nhat_ky(request):
    items, q = ActivityLog.objects.select_related("actor"), request.GET.get("q", "").strip()
    if q:
        items = items.filter(Q(object_id__icontains=q) | Q(action__icontains=q) | Q(actor__username__icontains=q) | Q(reason__icontains=q))
    trang = paginate(request, items)
    text = lambda d: ", ".join(f"{k}: {v}" for k, v in d.items()) if d else "-"
    rows = [(a, [localtime(a.created_at).strftime("%d/%m/%Y %H:%M:%S"), a.actor, a.action, f"{a.entity} {a.object_id}",
                 text(a.before), text(a.after), a.reason or "-"]) for a in trang]
    return render(request, "list.html", {"title": "Nhật ký hoạt động", "rows": rows, "items": trang, "q": q, "searchable": True,
        "heads": ["Lúc", "Người", "Thao tác", "Đối tượng", "Trước", "Sau", "Lý do"]})
