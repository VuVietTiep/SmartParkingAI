import csv
from pathlib import Path

from ai.plate import recognize_plate

files = sorted(p for p in Path("datasets/thu").iterdir()
               if p.suffix.lower() in {".jpg", ".jpeg", ".png"})

with open("docs/ket_qua_tuan1.csv", "w", newline="", encoding="utf-8-sig") as f:
    writer = csv.writer(f)
    writer.writerow(["file", "may_doc", "bien_that", "thoi_gian_ms"])
    for path in files:
        r = recognize_plate(path)
        writer.writerow([path.name, r["plate"], "", r["elapsed_ms"]])
        print(path.name, r["plate"], r["elapsed_ms"])