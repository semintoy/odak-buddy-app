"""Kamera soyutlamasi: Raspberry Pi'de Picamera2, digerlerinde OpenCV.

Kamera siyah ya da donmus goruntu verirse `healthy` False olur ve kamera
otomatik olarak yeniden acilir. Bu sirada gelen kareler veri setine yazilmamalidir.
"""
import sys
import time

import cv2
import numpy as np

import config

# Saglik kontrolu esikleri
BLACK_MEAN = 12      # ortalama parlaklik bunun altindaysa...
BLACK_STD = 4        # ...ve neredeyse hic doku yoksa: siyah kare
FROZEN_DIFF = 0.05   # ardisik kareler arasindaki ortalama fark bunun altindaysa: ayni kare
BAD_SECONDS = 2.0    # bu kadar sure kotu kare gelirse kamera yeniden acilir


class Camera:
    def __init__(self, source=None):
        """source: None -> otomatik; int -> webcam indeksi; str -> video dosyasi."""
        self.picam = None
        self.cap = None
        self.source = source
        self.healthy = True
        self.problem = ""
        self._bad_since = None
        self._prev_small = None
        self.reconnects = 0

        if source is None:
            try:
                from picamera2 import Picamera2

                self.picam = Picamera2()
                cfg = self.picam.create_preview_configuration(
                    # Picamera2'de "RGB888" bellekte BGR sirasindadir -> OpenCV ile uyumlu
                    main={"size": (config.FRAME_WIDTH, config.FRAME_HEIGHT), "format": "RGB888"}
                )
                self.picam.configure(cfg)
                self.picam.start()
                model = self.picam.camera_properties.get("Model", "bilinmiyor")
                self.info = {"backend": "picamera2", "model": model,
                             "size": [config.FRAME_WIDTH, config.FRAME_HEIGHT]}
                print(f"[kamera] Picamera2 kullaniliyor ({model})")
                return
            except Exception as e:  # Pi degilse veya kamera yoksa
                print(f"[kamera] Picamera2 acilamadi ({e}); OpenCV deneniyor")
                self.picam = None
                self.source = source = 0

        self._open_cv()
        self.info = {
            "backend": f"opencv-{self.cap.getBackendName()}",
            "source": source,
            "size": [int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
                     int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT))],
        }
        print(f"[kamera] OpenCV kaynagi: {source} {self.info}")

    def _open_cv(self):
        source = self.source
        if isinstance(source, int) and sys.platform == "win32":
            # Windows'ta varsayilan MSMF bazi kameralarda kare vermiyor; DirectShow daha guvenilir
            self.cap = cv2.VideoCapture(source, cv2.CAP_DSHOW)
        else:
            self.cap = cv2.VideoCapture(source)
        if isinstance(source, int):
            self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, config.FRAME_WIDTH)
            self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, config.FRAME_HEIGHT)
        if not self.cap.isOpened():
            raise RuntimeError(f"Kamera/video acilamadi: {source}")

    def _reopen(self):
        print(f"[kamera] goruntu bozuk ({self.problem}); kamera yeniden aciliyor")
        self.reconnects += 1
        try:
            if self.picam is not None:
                self.picam.stop()
                self.picam.start()
            else:
                self.cap.release()
                time.sleep(0.5)
                self._open_cv()
        except Exception as e:
            print(f"[kamera] yeniden acilamadi: {e}")
        self._bad_since = None
        self._prev_small = None

    def _check(self, frame):
        """Karenin siyah/donmus olup olmadigini kontrol eder."""
        now = time.time()
        small = cv2.resize(frame, (64, 48)).astype(np.float32)
        problem = ""
        if small.mean() < BLACK_MEAN and small.std() < BLACK_STD:
            problem = "siyah goruntu"
        elif self._prev_small is not None and np.abs(small - self._prev_small).mean() < FROZEN_DIFF:
            problem = "donmus goruntu"
        self._prev_small = small

        if not problem:
            self._bad_since = None
            self.healthy, self.problem = True, ""
            return
        # Ayni kare kisa sure tekrar edebilir (kamera fps'i dusukken); sure dolunca bozuk say
        self._bad_since = self._bad_since or now
        if now - self._bad_since >= BAD_SECONDS:
            self.healthy, self.problem = False, problem
            if now - self._bad_since >= BAD_SECONDS * 2:
                self._reopen()

    def read(self):
        """BGR kare dondurur, kare yoksa None. `healthy` alanini gunceller."""
        if self.picam is not None:
            frame = self.picam.capture_array()
        else:
            ok, frame = self.cap.read()
            if not ok:
                frame = None
        if frame is None:
            if isinstance(self.source, str):   # video dosyasi bitti
                return None
            self.healthy, self.problem = False, "kare alinamiyor"
            self._bad_since = self._bad_since or time.time()
            if time.time() - self._bad_since >= BAD_SECONDS:
                self._reopen()
            return np.zeros((config.FRAME_HEIGHT, config.FRAME_WIDTH, 3), np.uint8)
        if not isinstance(self.source, str):
            self._check(frame)
        return frame

    def release(self):
        if self.picam is not None:
            self.picam.stop()
            self.picam.close()
        if self.cap is not None:
            self.cap.release()
