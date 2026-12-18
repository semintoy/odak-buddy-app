"""Proje ayarlari. Esik degerlerini burada ayarla."""
import sys
from pathlib import Path

BASE_DIR = Path(sys._MEIPASS) if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
MODEL_PATH = BASE_DIR / "models" / "face_landmarker.task"
LOG_DIR = BASE_DIR / "logs"                  # ASIL veri seti (sadece gercek katilimcilar)
DENEME_LOG_DIR = BASE_DIR / "logs_deneme"    # deneme kayitlari (--deneme veya kisi K00)
SILINEN_DIR = BASE_DIR / "logs_silinen"      # silinenler buraya tasinir (geri alinabilir)
BEKLEYEN_DIR = BASE_DIR / "logs_bekleyen"    # panel kaydi burada tutulur; cikista secilen yere
                                             # (asil / deneme / sil) tasinir. Program yarida
                                             # kapanirsa kayit burada kalir, kaybolmaz.
DENEME_KISI = "K00"                          # bu kodla yapilan kayit her zaman denemedir

# --- YOLO (telefon + kisi tespiti) ---
YOLO_ENABLED = True
YOLO_MODEL_PATH = BASE_DIR / "models" / "yolo11n.pt"   # Ultralytics YOLO11 nano, COCO
YOLO_ONNX_PATH = BASE_DIR / "models" / "yolo11n.onnx"  # ayni model, ONNX (imgsz 320)
YOLO_BACKEND = "onnx"      # "onnx": OpenCV DNN (PyTorch gerekmez, Pi icin) | "ultralytics"
YOLO_IMGSZ = 320           # giris boyutu (kucuk = hizli; Pi icin 320 onerilir)
YOLO_MIN_CONF = 0.30       # bunun altindaki kutular hic dikkate alinmaz
YOLO_EVERY_SEC = 0.25      # YOLO en fazla saniyede 4 kez calisir (ayri is parcaciginda)
YOLO_MAX_AGE_SEC = 1.5     # bundan eski sonuc "yok" sayilir
PHONE_CONF = 0.45          # telefon bu guvenle gorulurse -> DIKKAT_DAGINIK_ASAGI (telefon)
PHONE_RULE = True          # False: telefon tespiti sadece kaydedilir, karara katilmaz
PERSON_RULE = True         # yuz yok ama kisi var -> KISI_YOK degil, dikkat daginik (yuzu donuk)
# Katilimci filtresi: YOLO sadece katilimciyi sayar (arka plandaki kisiler / telefonlar sayilmaz)
PERSON_MIN_AREA_FRAC = 0.20       # yuz yokken katilimci kutusu goruntunun en az %20'si olmali
PERSON_CENTER_RANGE = (0.20, 0.80)  # ... ve merkezi yatayda bu aralikta olmali
PHONE_NEAR_MARGIN = 0.25          # telefon, katilimci kutusunun %25 genisletilmis halinin icinde olmali
# (K001/K002 verisinde katilimci kutusu alanin %41-88'i, merkez 0,31-0,71; arka plandaki
#  kisiler en fazla %16 ve merkez 0,89-0,96 idi.)

# --- Ekranda gosterim ---
DRAW_MESH = True           # yuz agini ciz (.6. / l ile ac-kapa)
BIG_CAMERA = True          # kamera goruntusu buyuk (.5. / b ile ac-kapa)

# --- Kamera ---
FRAME_WIDTH = 640
FRAME_HEIGHT = 480

# --- Etiketler ---
FOCUSED = "ODAKLI"
LOOK_RIGHT = "SAGA_BAKIYOR"
LOOK_LEFT = "SOLA_BAKIYOR"
LOOK_DOWN = "ASAGI_BAKIYOR"
ABSENT = "KISI_YOK"
TURNED_AWAY = "YUZ_DONUK"      # yuz gorunmuyor ama YOLO kisiyi goruyor (basi tamamen donuk)

# --- Veri setindeki etiketler: numara = paneldeki tus (kullanicinin karari, 3 Aralik) ---
# etiket_no: 1 ODAKLI (gulen), 2 DIKKAT_DAGINIK (kizgin; saga/sola/baska yere),
#            3 DIKKAT_DAGINIK_ASAGI (kizgin; telefon, uyuklama), 4 KISI_YOK (saskin)
CLASS_FOCUSED = "ODAKLI"
CLASS_DISTRACTED = "DIKKAT_DAGINIK"
CLASS_DOWN = "DIKKAT_DAGINIK_ASAGI"
CLASS_ABSENT = "KISI_YOK"
CLASSES = [CLASS_FOCUSED, CLASS_DISTRACTED, CLASS_DOWN, CLASS_ABSENT]   # sira = etiket_no 1..4
CLASS_NO = {c: i + 1 for i, c in enumerate(CLASSES)}
# Ana etiket (3 sinif: odakli / dikkat daginik / yok) - 3 sinifli model egitmek icin
MAIN_CLASS = {
    CLASS_FOCUSED: "ODAKLI",
    CLASS_DISTRACTED: "DIKKAT_DAGINIK",
    CLASS_DOWN: "DIKKAT_DAGINIK",
    CLASS_ABSENT: "KISI_YOK",
}
CLASS_FACE = {CLASS_FOCUSED: "happy", CLASS_DISTRACTED: "angry", CLASS_DOWN: "angry",
              CLASS_ABSENT: "surprised"}
# Programin ic durumu (detay) -> etiket
CLASS_FOR_LABEL = {
    FOCUSED: CLASS_FOCUSED,
    LOOK_RIGHT: CLASS_DISTRACTED,
    LOOK_LEFT: CLASS_DISTRACTED,
    LOOK_DOWN: CLASS_DOWN,
    ABSENT: CLASS_ABSENT,
    TURNED_AWAY: CLASS_DISTRACTED,
}

# Etiket -> ekranda gosterilecek yuz
FACE_FOR_LABEL = {
    FOCUSED: "happy",
    LOOK_RIGHT: "angry",
    LOOK_LEFT: "angry",
    LOOK_DOWN: "angry",
    ABSENT: "surprised",
    TURNED_AWAY: "angry",
}

# --- Esikler ---
# Kalibrasyonda ekran + klavye taranir. Odakli bolge = taranan alan + asagidaki paylar.
# Tum acilar derece. Bakis (gaze) = bas yonu + gozun bas icindeki yonu.
#
# GOZ (asil olcu): bakis taranan alanin bu kadar disina cikarsa dikkat dagildi
GAZE_YAW_MARGIN_DEG = 7.0
GAZE_PITCH_MARGIN_DEG = 7.0       # klavyenin bu kadar altina bakmak -> ASAGI_BAKIYOR
GAZE_MIN_HALF_WIDTH_DEG = 8.0     # tarama dar kalsa bile ortancadan en az bu kadar pay
# BAS (ek kontrol): bas taramadakinden bu kadar fazla donerse, gozler ekranda gibi
# gorunse bile dikkat dagildi sayilir. Goze gore genis tutuldu.
HEAD_YAW_MARGIN_DEG = 12.0
HEAD_PITCH_MARGIN_DEG = 12.0
HEAD_MIN_HALF_WIDTH_DEG = 15.0
# Iris kaymasi -> goz acisi: aci = asin(kayma / goz_genisligi * EYE_GAIN)
# (goz genisligi ~30 mm, goz kuresi yaricapi ~12 mm -> ~2.5)
EYE_GAIN = 2.5
EYE_SMOOTH = 0.5                  # 1 = yumusatma yok, kucukdukce daha yumusak
EYE_V_NEUTRAL = -0.03             # duz bakarken irisin goz koseleri cizgisine gore dikey yeri
# Sadece gozlerle asagi bakma (blendshape eyeLookDown ortalamasi)
EYE_LOOK_DOWN_THRESHOLD = 0.55   # en az bu
EYE_LOOK_DOWN_MARGIN = 0.15      # alt kenara bakarkenki degerin bu kadar ustu
# Gozler kapali kabul esigi (blendshape eyeBlink ortalamasi)
EYE_CLOSED_THRESHOLD = 0.55
# Gozler bu kadar saniye kapali kalirsa "uyukluyor" -> ASAGI_BAKIYOR
SLEEP_SECONDS = 1.5
# Yuz bu kadar saniye gorunmezse KISI_YOK
ABSENT_SECONDS = 2.0

# Kamera goruntusu aynalanmis mi? (Picamera2 varsayilan: hayir)
# Not: sag/sol yonu artik kalibrasyondan otomatik bulunuyor.
MIRRORED = False

# --- Yumusatma ---
# --- Karar: ekrandaki yuzu hangi model belirlesin? (model_karar.py, Modeller/ klasoru) ---
# "C2sn" = 13 olcum + son 2 sn, ExtraTrees (dogrulama %94,4; 18 Aralik oncesi Random Forest %93,4). "A" = eski kurallar (%81,3).
# Digerleri (sunumda gostermek icin): "B", "BK", "C", "CK", "D". main.py --karar ile de secilir.
KARAR_MODELI = "C2sn"

# Ekrandaki durum, son SMOOTH_WINDOW_SEC icindeki cogunluk etiketine gore secilir
SMOOTH_WINDOW_SEC = 1.0

# --- Kalibrasyon ---
# Kisi bu sure boyunca ekrani ve klavyeyi bastan basa tarar -> odakli bolge ogrenilir
CALIBRATION_SECONDS = 30.0
CALIBRATION_SETTLE_SEC = 1.0      # ilk 1 sn (yerlesme) atlanir
CALIBRATION_MIN_SAMPLES = 60      # yuz bu kadar kare gorunmeden kalibrasyon bitmez
CALIBRATION_TRIM_PERCENT = 1.0    # en uctaki %1'lik ornekler atilir (anlik sapmalar)

# --- Veri kaydi ---
LOG_HZ = 5                 # CSV'ye saniyede kac satir yazilsin
SAVE_IMAGES = True         # Etiket klasorlerine ornek kare kaydet
IMAGE_EVERY_SEC = 2.0      # Kac saniyede bir kare kaydedilsin
SAVE_LANDMARKS = True      # Her kaydedilen kare icin 478x3 landmark .npy kaydet
JPEG_QUALITY = 85

# --- Etiket paneli (--panel): kisi durumunu .1. .2. .3. .4. ile kendisi etiketler ---
# Tus -> (gorev id, veri setindeki etiket, ekranda yazan ad, yuz, hazirlik sn)
# hazirlik: komuttan sonra bu kadar sure kaydedilmez (kisi pozisyon alir)
PANEL_LABELS = {
    "1": dict(id="p1_odakli", etiket=CLASS_FOCUSED, ad="ODAKLI CALISIYOR", yuz="happy",
              hazirlik=1.5),
    "2": dict(id="p2_dikkat", etiket=CLASS_DISTRACTED, ad="DIKKAT DAGINIK (baska yere bakiyor)",
              yuz="angry", hazirlik=1.5),
    "3": dict(id="p3_asagi", etiket=CLASS_DOWN,
              ad="DIKKAT DAGINIK (asagi: telefon / uyuklama)", yuz="angry", hazirlik=2.0),
    "4": dict(id="p4_yok", etiket=CLASS_ABSENT, ad="EKRANDA YOK", yuz="surprised",
              hazirlik=4.0),
}
PANEL_COMBO_TIMEOUT_SEC = 2.0   # . rakam . bu sure icinde yazilmali
PANEL_TAIL_TRIM_SEC = 1.5       # bolum bitince son 1,5 sn atilir (kisi komut yazarken)
PANEL_PREV_CHAR_SEC = 1.0       # noktadan hemen once harf/rakam yazildiysa komut sayilmaz ("2.1.3")

# --- Yonlendirmeli veri toplama (--collect) ---
COLLECT_IMAGE_EVERY_SEC = 0.5   # toplama modunda daha sik kare (egitim verisi)
# Her gorev: id, etiket, talimat, (metin), hazirlik sn (kayit yok, kisi pozisyon alir), sure sn.
# Not: OpenCV Turkce harf (s, g, i, o, u, c) cizemez, metinler ASCII.
_OKUMA = ("Odak takibi icin bir kamera, kisinin nereye baktigini her saniye olcer. "
          "Kisi ekrana bakiyorsa sistem onu odakli kabul eder ve ekranda gulen bir yuz gosterir. "
          "Kisi telefona bakarsa ya da basini cevirirse yuz kizar. Kisi masadan kalkarsa "
          "yuz sasirir. Bu calismada toplanan veriler, sistemi daha dogru hale getirmek icin "
          "kullanilacaktir. Lutfen bu metni normal hizinda, sonuna kadar oku.")
COLLECT_PROTOCOL = [
    dict(id="okuma", etiket=CLASS_FOCUSED, talimat="Asagidaki metni sessizce oku",
         metin=_OKUMA, hazirlik=1.5, sure=30),
    dict(id="yazma", etiket=CLASS_FOCUSED,
         talimat="Asagidaki cumleyi KLAVYEYE BAKARAK yaz (Turkce harf kullanma)",
         metin="bugun hava cok guzel ve ben derse odaklaniyorum", yazma=True,
         hazirlik=1.5, sure=25),
    dict(id="ekran_tara", etiket=CLASS_FOCUSED,
         talimat="Ekranin farkli yerlerine bak: koseler, kenarlar, orta",
         hazirlik=1.5, sure=15),
    dict(id="bas_saga", etiket=CLASS_DISTRACTED,
         talimat="Basini SAGA cevir, odada bir seye bak. Bip sesinde ekrana don",
         hazirlik=2.0, sure=15),
    dict(id="bas_sola", etiket=CLASS_DISTRACTED,
         talimat="Basini SOLA cevir, odada bir seye bak. Bip sesinde ekrana don",
         hazirlik=2.0, sure=15),
    dict(id="goz_saga", etiket=CLASS_DISTRACTED,
         talimat="Basini OYNATMADAN sadece GOZLERINLE saga, ekranin disina bak",
         hazirlik=2.0, sure=10),
    dict(id="goz_sola", etiket=CLASS_DISTRACTED,
         talimat="Basini OYNATMADAN sadece GOZLERINLE sola, ekranin disina bak",
         hazirlik=2.0, sure=10),
    dict(id="telefon", etiket=CLASS_DOWN,
         talimat="Telefonunu al ve ona bak (yoksa kucagina bak). Bip sesinde ekrana don",
         hazirlik=3.0, sure=25),
    dict(id="yukari", etiket=CLASS_DISTRACTED,
         talimat="Tavana / yukari bak, dusunuyormus gibi. Bip sesinde ekrana don",
         hazirlik=2.0, sure=10),
    dict(id="uyuklama", etiket=CLASS_DOWN,
         talimat="Gozlerini kapat, uyukluyormus gibi basini hafif dusur. Bip sesinde ac",
         hazirlik=2.0, sure=15),
    dict(id="ekran_tara2", etiket=CLASS_FOCUSED,
         talimat="Tekrar ekrana don, ekranin farkli yerlerine bak",
         hazirlik=1.5, sure=15),
    dict(id="kisi_yok", etiket=CLASS_ABSENT,
         talimat="Kalk ve kameranin gorus alanindan cik. Bip sesinde geri gel",
         hazirlik=5.0, sure=20),
    dict(id="okuma2", etiket=CLASS_FOCUSED, talimat="Geri geldin! Metni tekrar oku",
         metin=_OKUMA, hazirlik=3.0, sure=20),
]
