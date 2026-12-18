"""Kamera goruntusunun uzerine goruntu isleme sonuclarini cizer (sadece ekranda gosterim icin;
veri setine kaydedilen kareler cizimsiz, ham kalir).

Cizilenler:
- MediaPipe yuz agi (478 nokta, 2556 baglanti), goz ve kas konturlari, iris halkalari
- Bas yonu oku (burun ucundan; bas yaw/pitch acisi)
- Bakis yonu oklari (her gozden; bas + goz = bakis acisi)
- YOLO kutulari: cep telefonu (kirmizi), kisi (mavi)
- Ust bilgi seridi: bas ve bakis acilari, telefon guveni, YOLO suresi
"""
import math

import cv2
import numpy as np

from mediapipe.tasks.python import vision

C = vision.FaceLandmarksConnections
TESS = [(c.start, c.end) for c in C.FACE_LANDMARKS_TESSELATION]
CONTOURS = [(c.start, c.end) for c in (C.FACE_LANDMARKS_FACE_OVAL + C.FACE_LANDMARKS_LEFT_EYE +
                                       C.FACE_LANDMARKS_RIGHT_EYE + C.FACE_LANDMARKS_LEFT_EYEBROW +
                                       C.FACE_LANDMARKS_RIGHT_EYEBROW + C.FACE_LANDMARKS_LIPS)]
# Cizgileri tek komutla cizmek icin (n, 2) indeks dizileri: 2556 ayri cv2.line cagrisi ~13 ms surerken
# tek cv2.polylines ~1 ms; goruntu ayni.
TESS_IDX = np.array(TESS, np.int32)
CONTOUR_IDX = np.array(CONTOURS, np.int32)
IRISES = [[c.start for c in C.FACE_LANDMARKS_LEFT_IRIS], [c.start for c in C.FACE_LANDMARKS_RIGHT_IRIS]]
IRIS_CENTERS = (473, 468)
NOSE_TIP = 1

MESH = (90, 90, 90)
CONTOUR = (200, 200, 200)
IRIS = (255, 255, 0)
HEAD = (0, 165, 255)
GAZE = (0, 255, 0)
PHONE = (0, 0, 255)
PERSON = (255, 128, 0)
OTHER = (140, 140, 140)


def _arrow(img, p, yaw_deg, pitch_deg, length, color, th=2):
    """yaw + : kisinin soluna = aynalanmamis goruntude saga; pitch + : asagi."""
    dx = math.sin(math.radians(yaw_deg)) * length
    dy = math.sin(math.radians(pitch_deg)) * length
    q = (int(p[0] + dx), int(p[1] + dy))
    cv2.arrowedLine(img, (int(p[0]), int(p[1])), q, color, th, cv2.LINE_AA, tipLength=0.25)


def _label(img, text, org, color):
    (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
    x, y = org
    cv2.rectangle(img, (x, y - th - 6), (x + tw + 6, y), color, -1)
    cv2.putText(img, text, (x + 3, y - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1,
                cv2.LINE_AA)


def annotate(frame, f, mesh=True, info=True):
    """Cizimli bir KOPYA dondurur. f: FaceFeatures (yolo alanlari dahil)."""
    img = frame.copy()
    h, w = img.shape[:2]

    # --- YOLO kutulari ---
    if f.yolo_ok:
        for x1, y1, x2, y2, p in f.other_person_boxes:      # arka plan: sayilmaz
            cv2.rectangle(img, (x1, y1), (x2, y2), OTHER, 1, cv2.LINE_AA)
            _label(img, f"diger kisi {p:.2f}", (x1, max(y1, 44)), OTHER)
        for x1, y1, x2, y2, p in f.other_phone_boxes:
            cv2.rectangle(img, (x1, y1), (x2, y2), OTHER, 1, cv2.LINE_AA)
            _label(img, f"diger telefon {p:.2f}", (x1, max(y1, 44)), OTHER)
        for x1, y1, x2, y2, p in f.person_boxes:
            cv2.rectangle(img, (x1, y1), (x2, y2), PERSON, 2, cv2.LINE_AA)
            _label(img, f"katilimci {p:.2f}", (x1, max(y1, 44)), PERSON)
        for x1, y1, x2, y2, p in f.phone_boxes:
            cv2.rectangle(img, (x1, y1), (x2, y2), PHONE, 3, cv2.LINE_AA)
            _label(img, f"TELEFON {p:.2f}", (x1, max(y1, 44)), PHONE)

    # --- MediaPipe ---
    if f.face_present and f.landmarks is not None:
        pts = (f.landmarks[:, :2] * np.array([w, h])).astype(np.int32)
        if mesh:
            cv2.polylines(img, pts[TESS_IDX], False, MESH, 1, cv2.LINE_AA)
        cv2.polylines(img, pts[CONTOUR_IDX], False, CONTOUR, 1, cv2.LINE_AA)
        for ids in IRISES:
            if max(ids) < len(pts):
                c = pts[ids].mean(axis=0)
                r = max(2, int(np.linalg.norm(pts[ids] - c, axis=1).mean()))
                cv2.circle(img, (int(c[0]), int(c[1])), r, IRIS, 1, cv2.LINE_AA)
        # bas yonu (burun ucundan) ve bakis yonu (iki gozden)
        face_w = np.linalg.norm(pts[454] - pts[234])
        _arrow(img, pts[NOSE_TIP], f.yaw_deg, f.pitch_deg, face_w * 0.9, HEAD, 3)
        if f.eyes_valid or f.eye_yaw_deg or f.eye_pitch_deg:
            for i in IRIS_CENTERS:
                if i < len(pts):
                    _arrow(img, pts[i], f.gaze_yaw_deg, f.gaze_pitch_deg, face_w * 0.7, GAZE, 2)

    # --- bilgi seridi ---
    if info:
        cv2.rectangle(img, (0, 0), (w, 26), (0, 0, 0), -1)
        if f.face_present:
            txt = (f"BAS yaw {f.yaw_deg:+.0f} pitch {f.pitch_deg:+.0f} | "
                   f"BAKIS yaw {f.gaze_yaw_deg:+.0f} pitch {f.gaze_pitch_deg:+.0f} | "
                   f"goz kapali {f.eyes_closed_score:.2f}")
        else:
            txt = "YUZ YOK"
        if f.yolo_ok:
            txt += (f" | tel {f.phone_conf:.2f} katilimci {f.person_count}"
                    f"{' +' + str(len(f.other_person_boxes)) + ' diger' if f.other_person_boxes else ''}"
                    f" ({f.yolo_ms:.0f}ms)")
        cv2.putText(img, txt, (6, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1,
                    cv2.LINE_AA)
    return img

