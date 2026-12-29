"""Phát hiện vùng biển số bằng YOLO đã tinh chỉnh."""
from functools import lru_cache
from pathlib import Path

WEIGHTS = Path(__file__).parent / "weights" / "best.pt"


@lru_cache(maxsize=1)
def _model():
    from ultralytics import YOLO
    return YOLO(str(WEIGHTS))


def detect_plate(image, min_conf=0.4):
    """Trả về (ảnh cắt, bbox, conf, tên model) hoặc None.

    Chưa có best.pt thì coi cả ảnh là biển số (để thử OCR với ảnh đã cắt sẵn).
    """
    h, w = image.shape[:2]
    if not WEIGHTS.exists():
        return image, (0, 0, w, h), 1.0, "no-detector"
    boxes = _model()(image, conf=min_conf, verbose=False)[0].boxes
    if len(boxes) == 0:
        return None
    best = int(boxes.conf.argmax())
    x1, y1, x2, y2 = (int(v) for v in boxes.xyxy[best].tolist())
    return image[y1:y2, x1:x2], (x1, y1, x2, y2), float(boxes.conf[best]), WEIGHTS.name
