# Profiling com time.perf_counter() — padrão adotado em app.py

import sys
import time
from pathlib import Path

import cv2
import numpy as np
from ultralytics import YOLO

model = YOLO("models/yolov8n.pt")

# cv2.VideoCapture não suporta libcamera (câmera CSI) -- usa a mesma
# classe já definida em stream/capture_frames.py
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from stream.capture_frames import RpicamCapture  # noqa: E402
cap = RpicamCapture(0, 640, 480)

N = 50   # amostras para média estável
times = {"capture": [], "preproc": [], "infer": [], "postproc": [], "osd": []}

for _ in range(N):
    t0 = time.perf_counter()
    ret, frame = cap.read()
    times["capture"].append((time.perf_counter() - t0) * 1000)

    t1 = time.perf_counter()
    f  = cv2.resize(frame, (416, 416))   # BGR, sem converter
    times["preproc"].append((time.perf_counter() - t1) * 1000)

    t2 = time.perf_counter()
    results = model(f, verbose=False, imgsz=416)
    times["infer"].append((time.perf_counter() - t2) * 1000)

    t3 = time.perf_counter()
    boxes = results[0].boxes
    times["postproc"].append((time.perf_counter() - t3) * 1000)

    t4 = time.perf_counter()
    for box in boxes:
        x1,y1,x2,y2 = map(int, box.xyxy[0])
        cv2.rectangle(f, (x1,y1),(x2,y2),(0,255,0),2)
    times["osd"].append((time.perf_counter() - t4) * 1000)

cap.release()
total_mean = sum(np.mean(v) for v in times.values())
print(f"{'Etapa':12s} {'Média (ms)':>12s} {'% do total':>12s}")
for etapa, vals in times.items():
    m = np.mean(vals)
    print(f"{etapa:12s} {m:>12.1f} {m/total_mean*100:>11.1f}%")
print(f"{'TOTAL':12s} {total_mean:>12.1f}    FPS: {1000/total_mean:.1f}")
