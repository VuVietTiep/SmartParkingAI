from django.http import JsonResponse
from django.utils import timezone

from . import services
from .models import ParkingArea
from .permissions import admin_only, is_operator, member_only


@member_only
def bai(request):
    now, detail, areas = timezone.now(), is_operator(request.user), []
    for area in ParkingArea.objects.filter(active=True).select_related("type"):
        x, slots = services.area_summary(area, now), []
        for slot, state, last in x["slots"]:
            item = {"id": slot.pk, "code": slot.code, "state": state, "label": services.SLOT_LABELS[state]}
            if detail:
                item |= {"polygon": slot.polygon, "camera": last.camera.code if last else None,
                         "at": last.observed_at.isoformat() if last else None,
                         "score": float(last.score) if last and last.score is not None else None}
            slots.append(item)
        row = {"code": area.code, "type": area.type.name, "mode": area.mode, "slots": slots, "counts": x["counts"], "free": x["free"]}
        if detail:
            row |= {k: x[k] for k in ("working", "opened", "diff")} | {"capacity": area.capacity}
        areas.append(row)
    return JsonResponse({"at": now.isoformat(), "areas": areas})


@admin_only
def doanh_thu(request):
    from .views import between
    rows = services.revenue_by_day(between(services.paid(), "paid_at", request.GET))
    return JsonResponse({"total": sum(r["total"] for r in rows),
                         "days": [{**r, "day": r["day"].isoformat()} for r in reversed(rows)]})
