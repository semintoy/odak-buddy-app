"""Ekrandaki yuzu hangi model belirlesin? (config.KARAR_MODELI ya da main.py --karar)

Her modelin canli kodu kendi klasorundedir: Modeller/<klasor>/canli.py (icinde `Karar` sinifi).
Bu dosya yalnizca ortak kismi icerir:
  - Kurallar (state_classifier.py) her karede yine calisir: kayittaki "program tahmini" sutunlari
    kuralin tahminidir (A modeli bunlarla olculuyor); "uyukluyor" uyarisi da oradan gelir.
  - Ogrenen model saniyede 5 kez tahmin yapar (egitim verisiyle ayni hiz).
  - Tek kareye bakan modellerde (B, C, D) son 1 sn'nin cogunluk oyu alinir (kurallarla ayni);
    C2sn zaten son 2 sn'ye baktigi icin oylama yapmaz.
  - Model acilamazsa program kurallarla devam eder.
"""
import importlib.util
from collections import Counter, deque

import config
from state_classifier import StateClassifier

MODELLER = config.BASE_DIR / "Modeller"
KLASOR = {"A": "A_Kurallar", "B": "B_Klasik_Goruntu_Isleme", "BK": "B_Klasik_Goruntu_Isleme",
          "C": "C_MediaPipe_RF", "CK": "C_MediaPipe_RF", "D": "D_CNN", "C2sn": "C2sn_Zaman_Penceresi"}
AD = {"A": "A kurallar", "B": "B klasik GI + SVM", "BK": "B+K", "C": "C MediaPipe + RF", "CK": "C+K",
      "D": "D CNN", "C2sn": "C2sn son 2 sn + RF"}
NO_TO_LABEL = {1: config.FOCUSED, 3: config.LOOK_DOWN, 4: config.ABSENT}


def to_label(no, f):
    """Etiket numarasi -> programin ic durumu (ekrandaki yuz bundan secilir)."""
    if no == 2:   # dikkat daginik: yuz gorunmuyorsa "yuz donuk", yoksa bakis yonune gore
        if not f.face_present:
            return config.TURNED_AWAY
        return config.LOOK_RIGHT if f.gaze_yaw_deg < 0 else config.LOOK_LEFT
    return NO_TO_LABEL[no]


class OgrenenModel(StateClassifier):
    """Modellerin ortak kismi. Alt sinif yalnizca `tahmin(frame, f, now) -> (etiket_no, guven)` yazar."""
    oylama = True   # son 1 sn cogunluk oyu

    def __init__(self, calibration, ad):
        super().__init__(calibration)
        self.ad = AD[ad]
        self.last_t = None
        self.preds = deque()   # (zaman, etiket_no)
        self.guven = 0.0

    def tahmin(self, frame, f, now):
        raise NotImplementedError

    def update(self, f, now, frame=None):
        raw, _ = super().update(f, now)
        if self.last_t is None or now - self.last_t >= 1.0 / config.LOG_HZ:
            self.last_t = now
            no, self.guven = self.tahmin(frame, f, now)
            self.preds.append((now, no))
        keep = config.SMOOTH_WINDOW_SEC if self.oylama else 0.0
        while len(self.preds) > 1 and now - self.preds[0][0] > keep:
            self.preds.popleft()
        no = Counter(n for _, n in self.preds).most_common(1)[0][0]
        label = to_label(no, f)
        self.model_label = label
        self.reason = f"{self.ad} %{self.guven * 100:.0f}"
        return raw, label


def make_classifier(calibration, ad=None):
    """ad: A, B, BK, C, CK, D, C2sn (bos: config.KARAR_MODELI)."""
    ad = ad or config.KARAR_MODELI
    if ad != "A":
        klasor = MODELLER / KLASOR[ad]
        try:
            spec = importlib.util.spec_from_file_location(f"canli_{ad}", klasor / "canli.py")
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            clf = mod.Karar(calibration, klasor, ad)
            print(f"[karar] model: {AD[ad]} ({klasor.name})")
            return clf
        except Exception as e:
            print(f"[karar] {ad} modeli acilamadi ({e}); kurallar kullaniliyor")
    print("[karar] kurallar (A)")
    return StateClassifier(calibration)
