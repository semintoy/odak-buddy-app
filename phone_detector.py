"""YOLO ile telefon ve kisi tespiti (Ultralytics YOLO11n, COCO veri setiyle egitilmis).

- COCO siniflari: 0 = person (kisi), 67 = cell phone (cep telefonu).
- Ana dongu yavaslamasin diye YOLO ayri bir is parcaciginda (thread) calisir: ana dongu her
  karede en yeni kareyi birakir, YOLO bostaysa onu isler. Sonuc birkac kare gecikmeli gelir
  (YOLO_EVERY_SEC kadar), bu odak takibi icin yeterlidir.
- ultralytics kurulu degilse ya da model yuklenemezse sessizce kapanir (ok=False);
  program YOLO'suz calismaya devam eder.
"""
import threading
import time
from dataclasses import dataclass, field

import config

PERSON, PHONE = 0, 67


class OnnxYolo:
    """YOLO11'i PyTorch/ultralytics OLMADAN, OpenCV DNN modulu ile calistirir (Raspberry Pi icin).

    1. Letterbox: kare, en-boy orani korunarak imgsz x imgsz tuvale yerlestirilir (gri dolgu).
    2. blobFromImage: 0-1 olcekleme, BGR->RGB, NCHW.
    3. Cikti (1, 84, N): her aday icin [cx, cy, w, h, 80 sinif skoru].
    4. Esik + sinif basina NMS (Non-Maximum Suppression, IoU 0,45) -> kutular orijinal kareye donusturulur.
    """

    def __init__(self, path, imgsz):
        import cv2
        import numpy as np
        self.cv2 = cv2
        # bayt olarak oku: OpenCV, yolunda Turkce harf (or. Masaüstü) olan dosyayi acamiyor
        self.net = cv2.dnn.readNetFromONNX(np.frombuffer(path.read_bytes(), np.uint8))
        self.imgsz = imgsz

    def predict(self, frame, conf, classes):
        cv2, np = self.cv2, __import__("numpy")
        h, w = frame.shape[:2]
        s = self.imgsz / max(h, w)
        nh, nw = int(round(h * s)), int(round(w * s))
        canvas = np.full((self.imgsz, self.imgsz, 3), 114, np.uint8)
        top, left = (self.imgsz - nh) // 2, (self.imgsz - nw) // 2
        canvas[top:top + nh, left:left + nw] = cv2.resize(frame, (nw, nh), interpolation=cv2.INTER_LINEAR)
        self.net.setInput(cv2.dnn.blobFromImage(canvas, 1 / 255.0, swapRB=True))
        out = self.net.forward()[0].T                    # (N, 84)
        scores = out[:, 4:]
        out_boxes = []
        for c in classes:
            sc = scores[:, c]
            keep = sc >= conf
            if not keep.any():
                continue
            b, sc = out[keep, :4], sc[keep]
            xywh = np.stack([b[:, 0] - b[:, 2] / 2, b[:, 1] - b[:, 3] / 2, b[:, 2], b[:, 3]], 1)
            for i in np.array(cv2.dnn.NMSBoxes(xywh.tolist(), sc.tolist(), conf, 0.45)).ravel():
                x, y, bw, bh = xywh[i]
                x1, y1 = (x - left) / s, (y - top) / s
                x2, y2 = x1 + bw / s, y1 + bh / s
                out_boxes.append((c, float(sc[i]), max(0, x1), max(0, y1), min(w - 1, x2), min(h - 1, y2)))
        return out_boxes


@dataclass
class YoloResult:
    ok: bool = False             # YOLO calisiyor ve sonuc taze mi
    phone_conf: float = 0.0      # en guvenli telefon kutusunun guveni (yoksa 0)
    person_count: int = 0
    phone_boxes: list = field(default_factory=list)    # [(x1, y1, x2, y2, guven)] piksel
    person_boxes: list = field(default_factory=list)
    infer_ms: float = 0.0        # son tahminin suresi
    age: float = 0.0             # sonucun yasi (sn)


class PhoneDetector:
    def __init__(self):
        self.ok = False
        self._frame = None
        self._lock = threading.Lock()
        self._result = YoloResult()
        self._result_t = 0.0
        self._stop = False
        if not config.YOLO_ENABLED:
            return
        self.backend = None
        try:
            if config.YOLO_BACKEND == "onnx" and config.YOLO_ONNX_PATH.exists():
                self.model = OnnxYolo(config.YOLO_ONNX_PATH, config.YOLO_IMGSZ)
                self.backend = "onnx (OpenCV DNN)"
            else:
                from ultralytics import YOLO
                self.model = YOLO(str(config.YOLO_MODEL_PATH))
                self.backend = "ultralytics (PyTorch)"
            self.ok = True
        except Exception as e:
            print(f"[yolo] kapali ({e})")
            return
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        print(f"[yolo] yuklendi: {self.backend} (telefon + kisi tespiti)")

    def submit(self, frame):
        """Ana donguden: en yeni kareyi birak (kopyalanmaz; kareler her okumada yenidir)."""
        if self.ok:
            with self._lock:
                self._frame = frame

    def latest(self):
        """En son sonuc. Cok eskiyse (YOLO_MAX_AGE_SEC) ok=False doner."""
        with self._lock:
            r = self._result
            age = time.time() - self._result_t
        if not self.ok or age > config.YOLO_MAX_AGE_SEC:
            return YoloResult(ok=False)
        return YoloResult(True, r.phone_conf, r.person_count, r.phone_boxes, r.person_boxes,
                          r.infer_ms, age)

    def _loop(self):
        last = 0.0
        while not self._stop:
            wait = config.YOLO_EVERY_SEC - (time.time() - last)
            if wait > 0:
                time.sleep(wait)
            with self._lock:
                frame, self._frame = self._frame, None
            if frame is None:
                time.sleep(0.01)
                continue
            last = time.time()
            try:
                dets = self.detect(frame)
            except Exception as e:
                print(f"[yolo] tahmin hatasi: {e}")
                continue
            res = YoloResult(ok=True, infer_ms=(time.time() - last) * 1000)
            for c, p, x1, y1, x2, y2 in dets:
                box = (int(x1), int(y1), int(x2), int(y2), float(p))
                if int(c) == PHONE:
                    res.phone_boxes.append(box)
                    res.phone_conf = max(res.phone_conf, float(p))
                elif int(c) == PERSON:
                    res.person_boxes.append(box)
            res.person_count = len(res.person_boxes)
            with self._lock:
                self._result, self._result_t = res, time.time()

    def detect(self, frame):
        """[(sinif, guven, x1, y1, x2, y2)] - iki arka uc icin ayni bicim."""
        if isinstance(self.model, OnnxYolo):
            return self.model.predict(frame, config.YOLO_MIN_CONF, [PERSON, PHONE])
        r = self.model.predict(frame, imgsz=config.YOLO_IMGSZ, conf=config.YOLO_MIN_CONF,
                               classes=[PERSON, PHONE], verbose=False)[0]
        return [(int(c), float(p), *xyxy) for xyxy, c, p in
                zip(r.boxes.xyxy.tolist(), r.boxes.cls.tolist(), r.boxes.conf.tolist())]

    def close(self):
        self._stop = True
