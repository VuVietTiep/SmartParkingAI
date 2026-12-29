"""python -m scripts.evaluate data.yaml thu_muc_anh labels.csv

labels.csv có cột: file,plate
"""
import csv
import sys
from pathlib import Path

from ultralytics import YOLO

from ai.plate import recognize_plate
from ai.plate.detector import WEIGHTS
from ai.plate.normalize import make_plate_key

data_yaml, folder, labels = sys.argv[1:4]
box = YOLO(str(WEIGHTS)).val(data=data_yaml, split="test").box
p, r = box.mp, box.mr
print(f"Precision={p:.3f} Recall={r:.3f} F1={2 * p * r / (p + r + 1e-9):.3f}")
print(f"mAP50={box.map50:.3f} mAP50-95={box.map:.3f}")

with open(labels, encoding="utf-8-sig") as f:
    rows = list(csv.DictReader(f))
correct, times = 0, []
for row in rows:
    result = recognize_plate(Path(folder) / row["file"])
    correct += result["plate"] == make_plate_key(row["plate"])
    times.append(result["elapsed_ms"])
print(f"Đọc đúng cả biển: {correct}/{len(rows)} = {correct / len(rows):.1%}")
print(f"Thời gian trung bình: {sum(times) / len(times):.0f} ms")
