"""Model C2sn canli kullanim: 13 olcum + son 2 saniye, ExtraTrees (18 Aralik oncesi Random Forest). CANLI SISTEMIN MODELI.

Her tahminde (saniyede 5 kez, egitim verisiyle ayni hiz):
  1. O anki 13 olcum alinir (egitim veri setindeki sutunlarin aynisi, ayni sirayla).
  2. Son 10 olcum (2 sn) hafizada tutulur; 1 sn'den uzun kesintide hafiza sifirlanir.
  3. [simdi, ortalama, std, simdi - en eski] = 52 oznitelik -> ExtraTrees -> 4 etiket.
Egitim: egitim/egit_zaman.py (ayni pencere hesabi: window_feats).
"""
from collections import deque

import joblib
import numpy as np

from model_karar import OgrenenModel


def olcumler(f):
    """Egitim veri setindeki 13 olcum (veri_seti_disa_aktar.py), ayni sirayla."""
    x = np.array([f.face_present, f.gaze_yaw_deg, f.gaze_pitch_deg, f.eye_yaw_deg, f.eye_pitch_deg,
                  f.yaw_deg, f.pitch_deg, f.roll_deg, f.blink_left, f.blink_right, f.look_down,
                  f.phone_conf, min(f.person_count, 1)], np.float32)
    x[1:8] = np.clip(x[1:8], -90, 90)   # egitimde de kirpildi
    return x


class Karar(OgrenenModel):
    oylama = False   # zaten son 2 sn'ye bakiyor

    def __init__(self, calibration, klasor, ad):
        super().__init__(calibration, ad)
        kayit = joblib.load(klasor / "model_C2sn.joblib")
        self.model = kayit["model"]
        self.pencere = deque(maxlen=kayit["pencere_satir"])   # son 2 sn = 10 olcum
        self.son_t = None

    def tahmin(self, frame, f, now):
        if self.son_t is not None and now - self.son_t > 1.0:
            self.pencere.clear()          # uzun kesinti: egitimdeki gibi bastan
        self.son_t = now
        self.pencere.append(olcumler(f))
        seg = np.array(self.pencere)
        x = np.hstack([seg[-1], seg.mean(0), seg.std(0), seg[-1] - seg[0]])
        p = self.model.predict_proba(x[None])[0]
        return int(self.model.classes_[p.argmax()]), float(p.max())
