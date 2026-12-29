"""Chạy trên Google Colab (GPU): python train.py duong_dan/data.yaml"""
import sys

from ultralytics import YOLO

model = YOLO("yolov8n.pt")
model.train(data=sys.argv[1], epochs=60, imgsz=640, batch=16, patience=15,
            fliplr=0.0)  # không lật ảnh vì làm ngược chữ
print("Lấy file runs/detect/train*/weights/best.pt chép vào ai/plate/weights/")
