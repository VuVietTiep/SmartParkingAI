"""Chuẩn hóa và kiểm tra biển số Việt Nam (biển dân sự phổ biến)."""
import re

# Ký tự OCR hay đọc nhầm
TO_DIGIT = {"O": "0", "Q": "0", "D": "0", "I": "1", "L": "1", "Z": "2",
            "A": "4", "S": "5", "G": "6", "T": "7", "B": "8"}
TO_LETTER = {"0": "D", "1": "L", "2": "Z", "4": "A", "5": "S", "6": "G", "8": "B"}
PATTERN = re.compile(r"^\d{2}[A-ZĐ][A-Z0-9Đ]?\d{4,5}$")


def make_plate_key(text):
    """'29-H1 123.45' -> '29H112345'. Sửa nhầm lẫn theo vị trí ký tự."""
    chars = list(re.sub(r"[^A-Z0-9Đ]", "", (text or "").upper()))
    if not 7 <= len(chars) <= 9:
        return "".join(chars)
    tail = 5 if len(chars) == 9 else 4  # số ký tự cuối chắc chắn là chữ số
    for i in [0, 1, *range(len(chars) - tail, len(chars))]:
        chars[i] = TO_DIGIT.get(chars[i], chars[i])
    chars[2] = TO_LETTER.get(chars[2], chars[2])
    if chars[3] in "IOQ":  # biển Việt Nam không dùng các chữ này
        chars[3] = TO_DIGIT[chars[3]]
    return "".join(chars)


def is_valid_plate(key):
    return bool(PATTERN.match(key or ""))
