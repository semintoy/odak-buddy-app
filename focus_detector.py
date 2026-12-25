"""MediaPipe Face Landmarker ile yuz ozelliklerini cikarir."""
import math
from dataclasses import dataclass, field

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import BaseOptions, vision

import config

# Landmark indeksleri (MediaPipe face mesh, 478 nokta)
NOSE_TIP = 1
CHEEK_IMG_LEFT = 234    # kisinin sag yanagi (aynalanmamis goruntude solda)
CHEEK_IMG_RIGHT = 454   # kisinin sol yanagi
FOREHEAD = 10
CHIN = 152
EYE_IMG_LEFT = 33
EYE_IMG_RIGHT = 263
# Goz koseleri ve iris noktalari (iris: 468-472 ve 473-477, ilk nokta merkez)
EYE_A = (33, 133, list(range(468, 473)))    # goruntude soldaki goz
EYE_B = (362, 263, list(range(473, 478)))   # goruntude sagdaki goz


@dataclass
class FaceFeatures:
    face_present: bool = False
    yaw_ratio: float = 0.0      # + : kisinin soluna, - : kisinin sagina (aynalanmamis)
    pitch_ratio: float = 0.0    # buyudukce asagi
    yaw_deg: float = 0.0        # donusum matrisinden (ham, bilgi amacli)
    pitch_deg: float = 0.0
    roll_deg: float = 0.0
    blink_left: float = 0.0
    blink_right: float = 0.0
    look_down: float = 0.0
    # Goz (iris) yonu, derece. yaw + : kisinin soluna, pitch + : asagi (aynalanmamis)
    eye_yaw_deg: float = 0.0
    eye_pitch_deg: float = 0.0
    eyes_valid: bool = False    # goz kirpma vb. durumda son gecerli deger kullanilir
    landmarks: np.ndarray | None = field(default=None, repr=False)  # (478, 3) normalize
    # YOLO (telefon / kisi tespiti; phone_detector.py)
    yolo_ok: bool = False
    phone_conf: float = 0.0
    person_count: int = 0
    phone_boxes: list = field(default_factory=list, repr=False)
    person_boxes: list = field(default_factory=list, repr=False)
    yolo_ms: float = 0.0
    # Katilimci filtresi: person_count / phone_conf sadece katilimciyi sayar
    participant_box: tuple | None = field(default=None, repr=False)
    other_person_boxes: list = field(default_factory=list, repr=False)   # arka plandaki kisiler
    other_phone_boxes: list = field(default_factory=list, repr=False)    # katilimcidan uzak telefonlar

    @property
    def eyes_closed_score(self):
        return (self.blink_left + self.blink_right) / 2

    # Asil bakis yonu = bas yonu + gozun bas icindeki yonu
    @property
    def gaze_yaw_deg(self):
        return self.yaw_deg + self.eye_yaw_deg

    @property
    def gaze_pitch_deg(self):
        return self.pitch_deg + self.eye_pitch_deg


def _eye_offset(pts, corner1, corner2, iris_ids):
    """Irisin goz koseleri arasindaki konumu (goz genisligine oranla) ve goz genisligi.
    u + : goruntude saga, v + : goruntude asagi."""
    a, b = pts[corner1], pts[corner2]
    if a[0] > b[0]:
        a, b = b, a
    width = float(np.linalg.norm(b - a))
    if width < 1e-6:
        return 0.0, 0.0, 0.0
    axis = (b - a) / width
    perp = np.array([-axis[1], axis[0]])
    d = pts[iris_ids].mean(axis=0) - (a + b) / 2
    return float(d @ axis / width), float(d @ perp / width), width


def _inside(box, x, y):
    return box[0] <= x <= box[2] and box[1] <= y <= box[3]


def select_participant(f, persons, phones, shape):
    """YOLO kisi kutularindan katilimciyi secer, arka plandakileri ayirir.

    - Yuz gorunuyorsa: burun ucunu iceren kisi kutusu (birden fazlaysa en buyugu).
    - Yuz yoksa: goruntunun en az PERSON_MIN_AREA_FRAC'ini kaplayan ve merkezi yatayda
      PERSON_CENTER_RANGE icinde olan en buyuk kutu (arka plandakiler kucuk / kenarda kalir).
    - Telefonlar: merkezi katilimci kutusunun (PHONE_NEAR_MARGIN kadar genisletilmis) icinde
      olanlar sayilir. Katilimci bulunamazsa telefonlar sayilmaz.
    Sonuc: f.person_count (0/1), f.person_boxes ([katilimci]), f.phone_conf, f.phone_boxes
    sadece katilimciya aittir; digerleri other_* alanlarinda tutulur."""
    h, w = shape[:2]
    area = lambda b: (b[2] - b[0]) * (b[3] - b[1])
    part = None
    if f.face_present and f.landmarks is not None:
        nx, ny = f.landmarks[1, 0] * w, f.landmarks[1, 1] * h
        hits = [b for b in persons if _inside(b, nx, ny)]
        if hits:
            part = max(hits, key=area)
    if part is None:
        lo, hi = config.PERSON_CENTER_RANGE
        ok = [b for b in persons if area(b) >= config.PERSON_MIN_AREA_FRAC * w * h
              and lo <= (b[0] + b[2]) / 2 / w <= hi]
        if ok:
            part = max(ok, key=area)
    f.participant_box = part
    f.person_boxes = [part] if part else []
    f.other_person_boxes = [b for b in persons if b is not part]
    f.person_count = 1 if part else 0
    f.phone_boxes, f.other_phone_boxes = [], []
    if part:
        mx = (part[2] - part[0]) * config.PHONE_NEAR_MARGIN
        my = (part[3] - part[1]) * config.PHONE_NEAR_MARGIN
        near = (part[0] - mx, part[1] - my, part[2] + mx, part[3] + my)
        for b in phones:
            (f.phone_boxes if _inside(near, (b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
             else f.other_phone_boxes).append(b)
    else:
        f.other_phone_boxes = list(phones)
    f.phone_conf = max((b[4] for b in f.phone_boxes), default=0.0)


def _offset_to_deg(frac):
    """Goz genisligine oranli kaymayi goz kuresi donus acisina cevirir."""
    return math.degrees(math.asin(max(-1.0, min(1.0, frac * config.EYE_GAIN))))


def _euler_from_matrix(m):
    r = np.asarray(m)[:3, :3]
    sy = math.sqrt(r[0, 0] ** 2 + r[1, 0] ** 2)
    pitch = math.degrees(math.atan2(r[2, 1], r[2, 2]))
    yaw = math.degrees(math.atan2(-r[2, 0], sy))
    roll = math.degrees(math.atan2(r[1, 0], r[0, 0]))
    return yaw, pitch, roll


class FocusDetector:
    def __init__(self, model_path=config.MODEL_PATH, use_yolo=True):
        options = vision.FaceLandmarkerOptions(
            # bayt olarak ver: MediaPipe, yolunda Turkce harf (or. Masaüstü) olan dosyayi acamiyor
            base_options=BaseOptions(model_asset_buffer=model_path.read_bytes()),
            running_mode=vision.RunningMode.VIDEO,
            num_faces=1,
            output_face_blendshapes=True,
            output_facial_transformation_matrixes=True,
        )
        self.landmarker = vision.FaceLandmarker.create_from_options(options)
        self._last_ts = -1
        self._last_eye = (0.0, 0.0)
        self.yolo = None
        if use_yolo and config.YOLO_ENABLED:
            from phone_detector import PhoneDetector
            self.yolo = PhoneDetector()

    def process(self, frame_bgr, timestamp_ms):
        # detect_for_video kesin artan zaman damgasi ister
        ts = max(int(timestamp_ms), self._last_ts + 1)
        self._last_ts = ts

        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        result = self.landmarker.detect_for_video(image, ts)

        if not result.face_landmarks:
            return self._attach_yolo(FaceFeatures(face_present=False), frame_bgr)

        lm = np.array([[p.x, p.y, p.z] for p in result.face_landmarks[0]], dtype=np.float32)
        f = FaceFeatures(face_present=True, landmarks=lm)

        # Yaw: burun ucu (eski olcu, kayit/karsilastirma icin) yanaklarin ortasindan ne kadar kaymis
        x_l, x_r = lm[CHEEK_IMG_LEFT, 0], lm[CHEEK_IMG_RIGHT, 0]
        width = max(abs(x_r - x_l), 1e-6)
        f.yaw_ratio = float((lm[NOSE_TIP, 0] - (x_l + x_r) / 2) / width)
        if config.MIRRORED:
            f.yaw_ratio = -f.yaw_ratio

        # Pitch: burun ucu goz cizgisinin ne kadar altinda / yuz yuksekligi
        eye_y = (lm[EYE_IMG_LEFT, 1] + lm[EYE_IMG_RIGHT, 1]) / 2
        height = max(abs(lm[CHIN, 1] - lm[FOREHEAD, 1]), 1e-6)
        f.pitch_ratio = float((lm[NOSE_TIP, 1] - eye_y) / height)

        if result.facial_transformation_matrixes:
            f.yaw_deg, f.pitch_deg, f.roll_deg = _euler_from_matrix(
                result.facial_transformation_matrixes[0]
            )

        if result.face_blendshapes:
            bs = {c.category_name: c.score for c in result.face_blendshapes[0]}
            f.blink_left = bs.get("eyeBlinkLeft", 0.0)
            f.blink_right = bs.get("eyeBlinkRight", 0.0)
            f.look_down = (bs.get("eyeLookDownLeft", 0.0) + bs.get("eyeLookDownRight", 0.0)) / 2

        self._eye_gaze(f, lm, frame_bgr.shape)
        if config.MIRRORED:
            f.yaw_deg, f.eye_yaw_deg = -f.yaw_deg, -f.eye_yaw_deg
        return self._attach_yolo(f, frame_bgr)

    def _attach_yolo(self, f, frame):
        if self.yolo and self.yolo.ok:
            self.yolo.submit(frame)
            r = self.yolo.latest()
            f.yolo_ok, f.yolo_ms = r.ok, r.infer_ms
            if r.ok:
                select_participant(f, r.person_boxes, r.phone_boxes, frame.shape)
        return f

    def _eye_gaze(self, f, lm, shape):
        """Iki gozun iris konumundan bakis acisi (bas icinde)."""
        h, w = shape[:2]
        pts = lm[:, :2] * np.array([w, h], dtype=np.float32)  # piksel (en/boy orani dogru olsun)
        (ua, va, wa), (ub, vb, wb) = _eye_offset(pts, *EYE_A), _eye_offset(pts, *EYE_B)
        tot = wa + wb
        # Goz kirpilirken / goz cok kucukken iris guvenilmez -> son gecerli degeri tut
        if f.eyes_closed_score < config.EYE_CLOSED_THRESHOLD * 0.7 and tot > 4:
            # Kameraya daha dik bakan (daha genis gorunen) goze daha cok agirlik
            u = (ua * wa + ub * wb) / tot
            v = (va * wa + vb * wb) / tot
            # Goruntude saga (u+) = aynalanmamis goruntude kisinin soluna -> yaw +
            new = (_offset_to_deg(u), _offset_to_deg(v - config.EYE_V_NEUTRAL))
            # Iris kucuk gorundugu icin titrer: hafif yumusatma
            k = config.EYE_SMOOTH
            self._last_eye = tuple(k * n + (1 - k) * o for n, o in zip(new, self._last_eye))
            f.eyes_valid = True
        f.eye_yaw_deg, f.eye_pitch_deg = self._last_eye

    def close(self):
        self.landmarker.close()
        if self.yolo:
            self.yolo.close()
