"""python -m scripts.demo duong_dan_anh.jpg"""
import sys

from ai.plate import recognize_plate

print(recognize_plate(sys.argv[1]))
