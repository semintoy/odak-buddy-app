"""Kamera açmadan denemek için ÖRNEK oturumlar üretir (son 7 gün, gerçekçi rastgele davranış).
Dosya adları "ornek_" ile başlar, raporlarda "(ÖRNEK VERİ)" yazar.
Silmek için:  python -m koc.ornek_oturum --sil"""
import csv
import random
import sys
from datetime import datetime, timedelta

from koc import ayarlar
from koc.oturum_kaydi import OturumKaydi

SINIF = {1: "ODAKLI", 2: "DIKKAT_DAGINIK", 3: "DIKKAT_DAGINIK_ASAGI", 4: "KISI_YOK"}
DETAY = {1: ["ODAKLI"], 2: ["SAGA_BAKIYOR", "SOLA_BAKIYOR", "YUZ_DONUK"], 3: ["ASAGI_BAKIYOR"], 4: ["KISI_YOK"]}


def oturum_uret(baslangic, dakika, rnd):
    """Zamanla yorulan, ara ara telefona bakan bir öğrenci."""
    satirlar, t, sonu = [], 0, dakika * 60
    while t < sonu:
        yorgunluk = t / sonu
        r = rnd.random()
        if r < 0.70 - 0.25 * yorgunluk:
            no, sure = 1, rnd.randint(60, 600)
        elif r < 0.85:
            no, sure = 2, rnd.randint(3, 40)
        elif r < 0.96:
            no, sure = 3, rnd.randint(5, 120)
        else:
            no, sure = 4, rnd.randint(30, 300)
        telefon = no == 3 and rnd.random() < 0.7
        uyku = no == 3 and not telefon and rnd.random() < 0.3
        detay = rnd.choice(DETAY[no])
        for _ in range(min(sure, sonu - t)):
            satirlar.append((baslangic + timedelta(seconds=t), no, detay, telefon, uyku))
            t += 1
    return satirlar


def uret(adet=8):
    rnd = random.Random(42)
    simdi = datetime.now().replace(second=0, microsecond=0)
    ayarlar.OTURUM_DIR.mkdir(parents=True, exist_ok=True)
    yollar = []
    # geçmiş 6 gün x (sabah, öğleden sonra, akşam); aynı gün oturumlar çakışmaz
    secimler = rnd.sample([(g, s) for g in range(1, 7) for s in (9, 14, 20)], adet)
    for gun_once, saat in sorted(secimler, reverse=True):
        gun = simdi - timedelta(days=gun_once)
        bas = gun.replace(hour=saat + rnd.randint(0, 2), minute=rnd.randint(0, 50))
        yol = ayarlar.OTURUM_DIR / f"ornek_oturum_{bas:%Y%m%d_%H%M%S}.csv"
        with open(yol, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=OturumKaydi.ALANLAR)
            w.writeheader()
            for z, no, detay, tel, uyku in oturum_uret(bas, rnd.randint(25, 90), rnd):
                w.writerow({"zaman": z.isoformat(timespec="seconds"), "saniye": int((z - bas).total_seconds()),
                            "sinif_no": no, "sinif": SINIF[no], "detay": detay,
                            "telefon": int(tel), "uyukluyor": int(uyku)})
        yollar.append(yol)
    return yollar


def sil():
    n = 0
    for p in ayarlar.OTURUM_DIR.glob("ornek_*"):
        p.unlink()
        n += 1
    print(f"{n} örnek dosya silindi.")


if __name__ == "__main__":
    if "--sil" in sys.argv:
        sil()
    else:
        for y in uret():
            print("oluşturuldu:", y.name)
