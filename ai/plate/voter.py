"""Xử lý video: chỉ xác nhận biển xuất hiện nhiều lần, tránh ghi trùng."""
import time
from collections import deque


class PlateVoter:
    def __init__(self, window=10, min_votes=4, cooldown=30):
        self.recent = deque(maxlen=window)
        self.min_votes = min_votes
        self.cooldown = cooldown
        self.seen = {}

    def add(self, plate, now=None):
        """Gọi cho từng khung hình. Trả về biển khi được xác nhận, ngược lại None."""
        now = time.monotonic() if now is None else now
        self.recent.append(plate)
        if not plate or self.recent.count(plate) < self.min_votes:
            return None
        last = self.seen.get(plate)
        self.seen[plate] = now  # xe còn đứng đó thì tiếp tục giữ chặn
        if last is not None and now - last < self.cooldown:
            return None
        return plate
