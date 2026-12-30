import logging
import math
from time import perf_counter

logger = logging.getLogger(__name__)
STATES = ("free", "occupied", "unknown")


def _number(value, name, low=0.0, high=1.0):
    if isinstance(value, bool):
        raise ValueError(f"{name} phải là số")
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} phải là số")
    if not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f"{name} phải trong khoảng {low:g} đến {high:g}")
    return value


def check_plate(result):
    if not isinstance(result, dict) or not {"plate", "confidence", "bbox"} <= set(result):
        raise ValueError("recognize_plate() phải trả về dict có plate, confidence, bbox")
    plate, box = result["plate"], result["bbox"]
    if plate is not None and not isinstance(plate, str):
        raise ValueError("plate phải là chuỗi hoặc None")
    if box is not None:
        if len(box) != 4:
            raise ValueError("bbox phải là [x1, y1, x2, y2] hoặc None")
        box = [round(_number(v, "bbox", 0, 100_000)) for v in box]
        if box[0] >= box[2] or box[1] >= box[3]:
            raise ValueError("bbox phải có x1 < x2 và y1 < y2")
    return {"plate": (plate or "").strip()[:40] or None, "confidence": _number(result["confidence"], "confidence"),
            "bbox": box, "model": str(result.get("model") or "không rõ")[:64]}


def check_slots(results, zones):
    asked, clean = {z["slot_id"] for z in zones}, []
    for r in results:
        if not isinstance(r, dict) or "slot_id" not in r:
            raise ValueError("Mỗi kết quả của detect_slots() phải là dict có slot_id")
        ratio, conf = r.get("ratio"), r.get("confidence")
        if ratio is None and r.get("state") not in STATES:
            raise ValueError(f"state phải là một trong {', '.join(STATES)} khi không có ratio")
        clean.append({"slot_id": r["slot_id"], "state": r.get("state"),
                      "ratio": None if ratio is None else _number(ratio, "ratio"),
                      "confidence": None if conf is None else _number(conf, "confidence")})
    ids = [r["slot_id"] for r in clean]
    if len(ids) != len(set(ids)) or set(ids) != asked:
        raise ValueError("detect_slots() phải trả về đúng một kết quả cho mỗi slot_id trong zones")
    return clean


def read_plate(image_path):
    began = perf_counter()
    try:
        from ai.plate import recognize_plate
        result, error = check_plate(recognize_plate(str(image_path))), None
    except Exception as e:
        logger.exception("Lỗi đọc biển số %s", image_path)
        result, error = {"plate": None, "confidence": 0.0, "bbox": None, "model": "lỗi"}, f"{type(e).__name__}: {e}"
    return {**result, "elapsed_ms": round((perf_counter() - began) * 1000), "error": error}


def read_slots(frame, zones):
    from ai import slots
    return check_slots(slots.detect_slots(frame, zones), zones), str(getattr(slots, "MODEL", "không rõ"))[:64]
