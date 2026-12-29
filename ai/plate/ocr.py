"""Đọc ký tự bằng EasyOCR, ghép được biển 1 dòng và 2 dòng."""
from functools import lru_cache

ALLOWED = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZĐ-."


def join_lines(results):
    """results: [(box, text, conf)] của EasyOCR -> (chuỗi, độ tin cậy trung bình)."""
    if not results:
        return "", 0.0
    items = []
    for box, text, conf in results:
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        items.append((sum(ys) / len(ys), min(xs), max(ys) - min(ys), text, float(conf)))
    items.sort(key=lambda it: it[0])
    lines = [[items[0]]]
    for it in items[1:]:
        prev = lines[-1][-1]
        if abs(it[0] - prev[0]) > 0.5 * max(prev[2], 1):
            lines.append([it])
        else:
            lines[-1].append(it)
    text = "".join(it[3] for line in lines for it in sorted(line, key=lambda i: i[1]))
    return text, sum(it[4] for it in items) / len(items)


@lru_cache(maxsize=1)
def _reader():
    import easyocr
    import torch
    return easyocr.Reader(["en"], gpu=torch.cuda.is_available())


def read_text(crop):
    import cv2
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    if gray.shape[1] < 320:  # phóng to biển nhỏ
        scale = 320 / gray.shape[1]
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    # allowlist của model "en" không có chữ Đ
    return join_lines(_reader().readtext(gray, allowlist=ALLOWED.replace("Đ", "")))
