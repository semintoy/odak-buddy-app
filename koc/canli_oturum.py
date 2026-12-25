"""Web panelinden veya dogrudan baslatilan canli Odak Buddy oturumu.

- Asil projedeki camera.py, focus_detector.py, model_karar.py, state_classifier.py ve
  overlay.py modullerini degistirmeden kullanir.
- Kalibrasyon + her zaman ustte kalan yuzen Odak Buddy penceresini (koc/yuzen_yuz.py) acar.
- Her saniye koc/oturumlar/ icine CSV yazar (fotograf kaydedilmez).
- Web paneli ile koc/canli_durum.json, koc/canli_komut.json ve koc/canli_dur.flag uzerinden
  guvenli sekilde haberlesir. Kamera her durumda duzgunce kapatilir (surucu kilitlenmez).

Kullanim:
    python -m koc.canli_oturum
    python -m koc.canli_oturum --ustte 1 --kose sag_alt --boyut mini --hedef 25 --karar C2sn
"""
import argparse
import json
import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

# Kok proje klasorunu import yoluna ekle
KOK_DIR = Path(__file__).resolve().parent.parent
if str(KOK_DIR) not in sys.path:
    sys.path.insert(0, str(KOK_DIR))

import config
import overlay
from camera import Camera
from focus_detector import FocusDetector
from model_karar import make_classifier
from state_classifier import Calibration

from koc import ayarlar, ollama
from koc.oturum_kaydi import OturumKaydi
from koc.yuzen_yuz import YuzenBuddyPenceresi

DURUM_DOSYASI = ayarlar.VERI_DIR / "canli_durum.json"
KOMUT_DOSYASI = ayarlar.VERI_DIR / "canli_komut.json"
DUR_BAYRAGI = ayarlar.VERI_DIR / "canli_dur.flag"

MOTIVASYON_ODAKLI = [
    "Harika gidiyorsun!",
    "Süper odak, böyle devam!",
    "Akıştasın, çok iyi!",
    "Emeğin karşılığını verecek!",
]


def _json_yaz_atomik(yol, veri):
    gecici = yol.with_suffix(yol.suffix + ".tmp")
    try:
        gecici.write_text(json.dumps(veri, ensure_ascii=False), encoding="utf-8")
        os.replace(gecici, yol)
    except OSError:
        pass


def _komutlari_oku():
    if not KOMUT_DOSYASI.exists():
        return []
    try:
        veri = json.loads(KOMUT_DOSYASI.read_text(encoding="utf-8"))
        KOMUT_DOSYASI.unlink(missing_ok=True)
        return veri if isinstance(veri, list) else [veri]
    except (OSError, ValueError):
        return []


def _parse_args():
    p = argparse.ArgumentParser(description="Odak Buddy canli oturum (yuzen pencere)")
    p.add_argument("--source", default=os.environ.get("ODAK_KAYNAK"))   # deneme: kamera yerine video
    p.add_argument("--karar", default=None, choices=["A", "B", "BK", "C", "CK", "D", "C2sn"])
    p.add_argument("--ustte", type=int, default=1)
    p.add_argument("--kose", default="sag_alt")
    p.add_argument("--boyut", default="mini")
    p.add_argument("--hedef", type=int, default=0, help="Hedef calisma suresi (dakika, 0=serbest)")
    p.add_argument("--panel-ac", action="store_true", help="Bitince tarayicida paneli ac")
    return p.parse_args()


def calistir(args=None):
    args = args or _parse_args()
    DUR_BAYRAGI.unlink(missing_ok=True)
    KOMUT_DOSYASI.unlink(missing_ok=True)

    ollama.isit()  # dil modelini arka planda bellege yukle

    stop_event = threading.Event()
    recal_event = threading.Event()
    kilit = threading.Lock()

    paylasilan = {
        "aktif": True,
        "pid": os.getpid(),
        "faz": "baslatiliyor",
        "kalibrasyon_yuzde": 0.0,
        "kalibrasyon_kalan": config.CALIBRATION_SECONDS,
        "kalibrasyon_ornek": 0,
        "yuz_var": True,
        "kamera_uyari": "",
        "yuz": "happy",
        "sinif_no": 1,
        "sinif": config.CLASS_FOCUSED,
        "detay": config.FOCUSED,
        "telefon_anlik": False,
        "uyukluyor": False,
        "mesaj": "Kamera açılıyor...",
        "gecen_sn": 0,
        "masada_sn": 0,
        "odak_sn": 0,
        "odak_yuzde": 100,
        "seri_sn": 0,
        "en_uzun_seri_sn": 0,
        "telefon": 0,
        "daginik": 0,
        "hedef_dk": int(args.hedef or 0),
        "ustte_tut": bool(args.ustte),
        "kamera_goster": False,
        "boyut": args.boyut,
        "kose": args.kose,
        "oturum_id": None,
        "son_oturum_id": None,
        "hata": "",
        "son_bloklar": [],  # son 180 sn'nin sinif_no listesi (canli mini zaman cizgisi)
        "kare": None,
        "kapat": False,
        "komutlar": [],
    }

    def durum_yayinla():
        with kilit:
            kopya = {k: v for k, v in paylasilan.items() if k not in ("kare", "komutlar")}
        _json_yaz_atomik(DURUM_DOSYASI, kopya)

    durum_yayinla()

    def kamera_dongusu():
        cam = None
        detector = None
        kayit = None
        son_yayin = 0.0
        son_saniye = 0
        tel_onceki = False
        dag_onceki = False

        try:
            source = args.source
            if source is not None and str(source).isdigit():
                source = int(source)
            cam = Camera(source)
            detector = FocusDetector()

            def kalibre_et():
                samples = []
                start = time.time()
                son_kal_yayin = 0.0
                with kilit:
                    paylasilan["faz"] = "kalibrasyon"
                    paylasilan["kalibrasyon_yuzde"] = 0.0
                    paylasilan["kalibrasyon_kalan"] = config.CALIBRATION_SECONDS
                    paylasilan["kalibrasyon_ornek"] = 0
                    paylasilan["mesaj"] = "Ekrana ve klavyeye gözlerinle bakarak tara"
                durum_yayinla()

                while not stop_event.is_set():
                    if DUR_BAYRAGI.exists():
                        stop_event.set()
                        return None
                    now = time.time()
                    elapsed = now - start
                    left = config.CALIBRATION_SECONDS - elapsed
                    if left <= 0 and len(samples) >= config.CALIBRATION_MIN_SAMPLES:
                        break
                    frame = cam.read()
                    if frame is None:
                        time.sleep(0.02)
                        continue
                    if not cam.healthy:
                        with kilit:
                            paylasilan["kamera_uyari"] = cam.problem or "Görüntü alınamıyor"
                            paylasilan["kare"] = frame
                        durum_yayinla()
                        start, samples = time.time(), []
                        time.sleep(0.05)
                        continue
                    f = detector.process(frame, now * 1000)
                    if f.face_present and elapsed >= config.CALIBRATION_SETTLE_SEC:
                        samples.append(Calibration.sample(now, f))
                    ann = overlay.annotate(frame, f, mesh=config.DRAW_MESH, info=False)
                    frac = min(100.0, 100.0 * elapsed / config.CALIBRATION_SECONDS)
                    with kilit:
                        paylasilan["kamera_uyari"] = ""
                        paylasilan["yuz_var"] = bool(f.face_present)
                        paylasilan["kalibrasyon_yuzde"] = round(frac, 1)
                        paylasilan["kalibrasyon_kalan"] = max(0.0, left)
                        paylasilan["kalibrasyon_ornek"] = len(samples)
                        paylasilan["kare"] = ann
                    if now - son_kal_yayin >= 0.35:
                        son_kal_yayin = now
                        durum_yayinla()
                    time.sleep(0.01)

                if stop_event.is_set() or len(samples) < config.CALIBRATION_MIN_SAMPLES:
                    return None
                return Calibration.from_sweep(samples)

            cal = kalibre_et()
            if cal is None:
                return

            classifier = make_classifier(cal, args.karar)
            kayit = OturumKaydi()
            oturum_id = kayit.yol.stem
            baslangic = time.time()

            with kilit:
                paylasilan["faz"] = "calisiyor"
                paylasilan["oturum_id"] = oturum_id
                paylasilan["mesaj"] = MOTIVASYON_ODAKLI[0]
            durum_yayinla()

            while not stop_event.is_set():
                if DUR_BAYRAGI.exists():
                    stop_event.set()
                    break

                if recal_event.is_set():
                    recal_event.clear()
                    yeni_cal = kalibre_et()
                    if yeni_cal is None:
                        break
                    classifier.cal = yeni_cal
                    with kilit:
                        paylasilan["faz"] = "calisiyor"

                frame = cam.read()
                if frame is None:
                    time.sleep(0.02)
                    continue
                now = time.time()

                if not cam.healthy:
                    with kilit:
                        paylasilan["kamera_uyari"] = cam.problem or "Görüntü alınamıyor"
                        paylasilan["kare"] = frame
                    if now - son_yayin >= 0.4:
                        son_yayin = now
                        durum_yayinla()
                    time.sleep(0.05)
                    continue

                f = detector.process(frame, now * 1000)
                _, label = classifier.update(f, now, frame)
                sinif = config.CLASS_FOR_LABEL[label]
                sinif_no = config.CLASS_NO[sinif]
                telefon_anlik = bool(getattr(f, "phone_conf", 0.0) >= config.PHONE_CONF)
                uyukluyor = bool(getattr(classifier, "eyes_closed_long", False))
                yuz = config.FACE_FOR_LABEL[label]

                kayit.ekle(now, sinif_no, sinif, detay=label, telefon=telefon_anlik, uyukluyor=uyukluyor)

                # Saniye bazli canli istatistik guncelle
                sn_tam = int(now)
                if sn_tam != son_saniye:
                    son_saniye = sn_tam
                    with kilit:
                        paylasilan["gecen_sn"] = int(now - baslangic)
                        if sinif_no != 4:
                            paylasilan["masada_sn"] += 1
                        if sinif_no == 1:
                            paylasilan["odak_sn"] += 1
                            paylasilan["seri_sn"] += 1
                            if paylasilan["seri_sn"] > paylasilan["en_uzun_seri_sn"]:
                                paylasilan["en_uzun_seri_sn"] = paylasilan["seri_sn"]
                        else:
                            paylasilan["seri_sn"] = 0
                        m = paylasilan["masada_sn"]
                        paylasilan["odak_yuzde"] = round(100 * paylasilan["odak_sn"] / m) if m else 100
                        if telefon_anlik and not tel_onceki:
                            paylasilan["telefon"] += 1
                        tel_onceki = telefon_anlik
                        dag_simdi = sinif_no in (2, 3)
                        if dag_simdi and not dag_onceki:
                            paylasilan["daginik"] += 1
                        dag_onceki = dag_simdi
                        blok = paylasilan["son_bloklar"]
                        blok.append(sinif_no)
                        if len(blok) > 180:
                            del blok[:-180]

                # Motivasyon mesaji
                if telefon_anlik:
                    mesaj = "Telefonu kenara bırakalım mı?"
                elif uyukluyor:
                    mesaj = "Kısa bir esneme molası iyi gelir!"
                elif sinif_no == 1:
                    mesaj = MOTIVASYON_ODAKLI[(int(now) // 20) % len(MOTIVASYON_ODAKLI)]
                elif sinif_no == 4:
                    mesaj = "Neredesin? Seni bekliyorum!"
                else:
                    mesaj = "Hadi ekrana dönelim!"

                with kilit:
                    goster_cam = paylasilan["kamera_goster"]
                kare_out = overlay.annotate(frame, f, mesh=config.DRAW_MESH, info=False) if goster_cam else None

                # Web'den gelen komutlari kontrol et
                komutlar = _komutlari_oku()
                for k in komutlar:
                    if k.get("komut") == "kalibrasyon":
                        recal_event.set()
                    elif k.get("komut") == "bitir":
                        stop_event.set()

                with kilit:
                    paylasilan["kamera_uyari"] = ""
                    paylasilan["yuz_var"] = bool(f.face_present)
                    paylasilan["yuz"] = yuz
                    paylasilan["sinif_no"] = sinif_no
                    paylasilan["sinif"] = sinif
                    paylasilan["detay"] = label
                    paylasilan["telefon_anlik"] = telefon_anlik
                    paylasilan["uyukluyor"] = uyukluyor
                    paylasilan["mesaj"] = mesaj
                    if kare_out is not None:
                        paylasilan["kare"] = kare_out
                    if komutlar:
                        paylasilan["komutlar"].extend(komutlar)

                if now - son_yayin >= 0.45:
                    son_yayin = now
                    durum_yayinla()
                time.sleep(0.01)

        except Exception as exc:
            with kilit:
                if cam is None:
                    paylasilan["hata"] = ("Kamera açılamadı. Takılı olduğundan ve başka bir programın (Zoom, Teams, "
                                          "tarayıcı) kullanmadığından emin ol, sonra tekrar dene.")
                else:
                    paylasilan["hata"] = f"Oturum hatası: {exc}"
        finally:
            yol = kayit.kapat() if kayit else None
            if detector:
                try:
                    detector.close()
                except Exception:
                    pass
            if cam:
                try:
                    cam.release()
                except Exception:
                    pass
            DUR_BAYRAGI.unlink(missing_ok=True)
            KOMUT_DOSYASI.unlink(missing_ok=True)
            with kilit:
                paylasilan["aktif"] = False
                paylasilan["son_oturum_id"] = yol.stem if yol else None
                if yol is not None:
                    paylasilan["faz"] = "bitti"
                    paylasilan["kapat"] = False
                else:
                    paylasilan["faz"] = "bosta"
                    paylasilan["kapat"] = True
            durum_yayinla()

    def _panel_portu_bul():
        port_dosyasi = ayarlar.VERI_DIR / "panel_port.txt"
        adaylar = []
        try:
            adaylar.append(int(port_dosyasi.read_text(encoding="utf-8").strip()))
        except Exception:
            pass
        adaylar.extend(range(8765, 8776))
        for p in adaylar:
            try:
                with socket.create_connection(("127.0.0.1", p), timeout=0.25):
                    return p
            except OSError:
                continue
        return None

    def on_aksiyon(secim, oturum_id):
        if secim == "sonra":
            return
        if secim == "rapor" and oturum_id:
            ek = f"#oturum={oturum_id}&rapor=1"
        elif secim == "plan":
            ek = "#plan"
        elif secim == "oturumlar":
            ek = f"#oturum={oturum_id}" if oturum_id else "#oturumlar"
        else:
            return
        port = _panel_portu_bul()
        if port:
            webbrowser.open(f"http://127.0.0.1:{port}/{ek}")

    def durum_al():
        with kilit:
            komutlar = list(paylasilan["komutlar"])
            paylasilan["komutlar"].clear()
            return {
                "faz": paylasilan["faz"],
                "kalibrasyon_yuzde": paylasilan["kalibrasyon_yuzde"],
                "kalibrasyon_kalan": paylasilan["kalibrasyon_kalan"],
                "kalibrasyon_ornek": paylasilan["kalibrasyon_ornek"],
                "yuz_var": paylasilan["yuz_var"],
                "kamera_uyari": paylasilan["kamera_uyari"],
                "yuz": paylasilan["yuz"],
                "telefon_anlik": paylasilan["telefon_anlik"],
                "uyukluyor": paylasilan["uyukluyor"],
                "mesaj": paylasilan["mesaj"],
                "gecen_sn": paylasilan["gecen_sn"],
                "odak_yuzde": paylasilan["odak_yuzde"],
                "son_oturum_id": paylasilan["son_oturum_id"],
                "kare": paylasilan["kare"],
                "kapat": paylasilan["kapat"],
                "komutlar": komutlar,
            }

    def on_bitir():
        stop_event.set()

    def on_kalibre():
        recal_event.set()

    def on_ayar(**kw):
        with kilit:
            paylasilan.update(kw)
        durum_yayinla()

    t = threading.Thread(target=kamera_dongusu, daemon=True)
    t.start()

    pencere = YuzenBuddyPenceresi(
        durum_al=durum_al,
        on_bitir=on_bitir,
        on_kalibre=on_kalibre,
        on_ayar=on_ayar,
        on_aksiyon=on_aksiyon,
        ustte_tut=bool(args.ustte),
        kose=args.kose,
        boyut=args.boyut,
        hedef_dk=args.hedef,
    )
    pencere.calistir()

    stop_event.set()
    t.join(timeout=6.0)
    with kilit:
        paylasilan["aktif"] = False
        paylasilan["faz"] = "bosta"
    durum_yayinla()

    son_id = paylasilan.get("son_oturum_id")
    if args.panel_ac and son_id:
        from koc import panel
        panel.ac(son_id)
    return son_id


if __name__ == "__main__":
    calistir()
