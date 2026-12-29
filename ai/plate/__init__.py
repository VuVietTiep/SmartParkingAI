"""Giao tiếp với web: recognize_plate(image)."""
import time

from .detector import detect_plate
from .normalize import is_valid_plate, make_plate_key
from .ocr import read_text


def recognize_plate(image):
    """image: đường dẫn ảnh hoặc mảng BGR của OpenCV."""
    import cv2
    start = time.perf_counter()
    if not hasattr(image, "shape"):
        import numpy as np
        # đọc kiểu này để không lỗi với đường dẫn tiếng Việt trên Windows
        image = cv2.imdecode(np.fromfile(str(image), dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("Không đọc được ảnh")

    result = {"plate": None, "raw_text": "", "confidence": 0.0,
              "valid": False, "bbox": None, "model": ""}
    found = detect_plate(image)
    if found:
        crop, bbox, det_conf, model = found
        raw, ocr_conf = read_text(crop)
        key = make_plate_key(raw)
        result.update(plate=key or None, raw_text=raw, bbox=bbox, model=model,
                      confidence=round(det_conf * ocr_conf, 4),
                      valid=is_valid_plate(key))
    result["elapsed_ms"] = int((time.perf_counter() - start) * 1000)
    return result
