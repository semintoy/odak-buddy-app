"""Yuz ozelliklerinden odak durumu etiketi cikarir (kural tabanli + yumusatma)."""
from collections import Counter, deque

import numpy as np

import config


def _range(x, trim, margin, min_half):
    """Ornek dagiliminin uclari (+ pay). Ornekler dar ise ortancadan en az min_half."""
    lo, hi = np.percentile(x, [trim, 100 - trim])
    med = float(np.median(x))
    return float(min(lo - margin, med - min_half)), float(max(hi + margin, med + min_half))


class Calibration:
    """Kalibrasyonda ogrenilen "odakli bolge".

    Kisi CALIBRATION_SECONDS boyunca ekrani ve klavyeyi bastan basa tarar.
    - Asil olcu GOZ: bakis yonu (bas + goz) bu taramanin kapsadigi alanda ise ODAKLI.
    - BAS da kontrol edilir: bas, taramadakinden belirgin sekilde fazla donerse
      gozler ekranda gibi gorunse bile dikkat dagilmis sayilir.
    """

    KEYS = ("gaze_yaw_lo", "gaze_yaw_hi", "gaze_pitch_hi",
            "head_yaw_lo", "head_yaw_hi", "head_pitch_hi",
            "look_down_hi", "yaw", "pitch", "n_samples")

    def __init__(self, gaze_yaw_lo, gaze_yaw_hi, gaze_pitch_hi, head_yaw_lo, head_yaw_hi,
                 head_pitch_hi, look_down_hi, yaw=0.0, pitch=0.0, n_samples=0, samples=None):
        self.gaze_yaw_lo, self.gaze_yaw_hi = gaze_yaw_lo, gaze_yaw_hi
        self.gaze_pitch_hi = gaze_pitch_hi
        self.head_yaw_lo, self.head_yaw_hi = head_yaw_lo, head_yaw_hi
        self.head_pitch_hi = head_pitch_hi
        self.look_down_hi = look_down_hi
        self.yaw, self.pitch = yaw, pitch  # taramadaki ortanca yaw_ratio/pitch_ratio (kayit icin)
        self.n_samples = n_samples
        self.samples = samples  # sadece yeni kalibrasyonda dolu

    def to_dict(self):
        return {k: getattr(self, k) for k in self.KEYS}

    SAMPLE_COLUMNS = ("timestamp", "gaze_yaw_deg", "gaze_pitch_deg", "head_yaw_deg",
                      "head_pitch_deg", "look_down", "yaw_ratio", "pitch_ratio")

    @classmethod
    def from_sweep(cls, samples):
        """samples: SAMPLE_COLUMNS sirasinda tuple listesi (ekran + klavye taramasi)."""
        a = np.array(samples, dtype=float)
        q = config.CALIBRATION_TRIM_PERCENT  # anlik sapmalari at
        g_lo, g_hi = _range(a[:, 1], q, config.GAZE_YAW_MARGIN_DEG, config.GAZE_MIN_HALF_WIDTH_DEG)
        _, gp_hi = _range(a[:, 2], q, config.GAZE_PITCH_MARGIN_DEG, 0)
        h_lo, h_hi = _range(a[:, 3], q, config.HEAD_YAW_MARGIN_DEG, config.HEAD_MIN_HALF_WIDTH_DEG)
        _, hp_hi = _range(a[:, 4], q, config.HEAD_PITCH_MARGIN_DEG, 0)
        ld_hi = max(config.EYE_LOOK_DOWN_THRESHOLD,
                    float(np.percentile(a[:, 5], 100 - q)) + config.EYE_LOOK_DOWN_MARGIN)
        return cls(g_lo, g_hi, gp_hi, h_lo, h_hi, hp_hi, ld_hi,
                   float(np.median(a[:, 6])), float(np.median(a[:, 7])), len(samples), samples)

    @staticmethod
    def sample(now, f):
        return (round(now, 3), f.gaze_yaw_deg, f.gaze_pitch_deg, f.yaw_deg, f.pitch_deg,
                f.look_down, f.yaw_ratio, f.pitch_ratio)


class StateClassifier:
    ad = "A kurallar"

    def __init__(self, calibration):
        self.cal = calibration
        self.last_face_time = None
        self.eyes_closed_since = None
        self.history = deque()  # (zaman, etiket)
        self.eyes_closed_long = False
        self.reason = ""  # son karari ne verdi: "goz" / "bas" / "gozler kapali"
        # Kayit icin kuralin karari ayrica saklanir (model_karar.py ekrandaki karari degistirse de)
        self.rule_label, self.rule_reason = config.ABSENT, ""
        self.model_label = ""   # model kullanilmiyorsa bos

    def raw_label(self, f, now):
        """Tek kare icin anlik etiket."""
        if not f.face_present:
            if self.last_face_time is None or now - self.last_face_time >= config.ABSENT_SECONDS:
                # YOLO kisiyi goruyorsa kisi yerinde ama yuzu donuk (arkasini donmus, egilmis)
                if config.PERSON_RULE and f.yolo_ok and f.person_count > 0:
                    self.reason = "yuz yok, kisi var (YOLO)"
                    return config.TURNED_AWAY
                self.reason = ""
                return config.ABSENT
            # Kisa sureli kayip (kafa cok donmus olabilir): son etiketi koru
            return self.history[-1][1] if self.history else config.ABSENT

        self.last_face_time = now

        # Uyuklama: gozler uzun sure kapali
        if f.eyes_closed_score >= config.EYE_CLOSED_THRESHOLD:
            self.eyes_closed_since = self.eyes_closed_since or now
        else:
            self.eyes_closed_since = None
        self.eyes_closed_long = (
            self.eyes_closed_since is not None and now - self.eyes_closed_since >= config.SLEEP_SECONDS
        )

        c = self.cal
        self.reason = ""
        # 0) YOLO: goruntude telefon varsa kisi telefonla ilgileniyor
        if config.PHONE_RULE and f.yolo_ok and f.phone_conf >= config.PHONE_CONF:
            self.reason = f"telefon (YOLO {f.phone_conf:.2f})"
            return config.LOOK_DOWN
        # 1) GOZ: bakis yonu (bas + goz) ogrenilen alanin disinda mi?
        # 2) BAS: bas, taramadakinden belirgin fazla donmus mu?
        # yaw + : kisinin soluna (MIRRORED ise focus_detector cevirir)
        if f.gaze_yaw_deg < c.gaze_yaw_lo or f.yaw_deg < c.head_yaw_lo:
            self.reason = "goz" if f.gaze_yaw_deg < c.gaze_yaw_lo else "bas"
            return config.LOOK_RIGHT
        if f.gaze_yaw_deg > c.gaze_yaw_hi or f.yaw_deg > c.head_yaw_hi:
            self.reason = "goz" if f.gaze_yaw_deg > c.gaze_yaw_hi else "bas"
            return config.LOOK_LEFT
        if self.eyes_closed_long:
            self.reason = "gozler kapali"
            return config.LOOK_DOWN
        if f.gaze_pitch_deg > c.gaze_pitch_hi or f.look_down >= c.look_down_hi:
            self.reason = "goz"
            return config.LOOK_DOWN
        if f.pitch_deg > c.head_pitch_hi:
            self.reason = "bas"
            return config.LOOK_DOWN
        return config.FOCUSED

    def update(self, f, now, frame=None):   # frame: ogrenen modeller icin (model_karar.py)
        """(anlik_etiket, yumusatilmis_etiket) dondurur."""
        raw = self.raw_label(f, now)
        self.history.append((now, raw))
        while self.history and now - self.history[0][0] > config.SMOOTH_WINDOW_SEC:
            self.history.popleft()
        smooth = Counter(lbl for _, lbl in self.history).most_common(1)[0][0]
        self.rule_label, self.rule_reason = smooth, self.reason
        return raw, smooth
