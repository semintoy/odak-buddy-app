"""Canlı modda her saniye bir satır yazar: saat + etiket. Kamera görüntüsü KAYDEDİLMEZ."""
import csv
import time
from collections import Counter
from datetime import datetime

from koc import ayarlar


class OturumKaydi:
    ALANLAR = ["zaman", "saniye", "sinif_no", "sinif", "detay", "telefon", "uyukluyor"]

    def __init__(self, on_ek="oturum"):
        ayarlar.OTURUM_DIR.mkdir(parents=True, exist_ok=True)
        self.baslangic = time.time()
        ad = f"{on_ek}_{datetime.now():%Y%m%d_%H%M%S}.csv"
        self.yol = ayarlar.OTURUM_DIR / ad
        self._dosya = open(self.yol, "w", newline="", encoding="utf-8")
        self._yazici = csv.DictWriter(self._dosya, fieldnames=self.ALANLAR)
        self._yazici.writeheader()
        self._saniye = None
        self._oylar = Counter()
        self._son = {}
        self.satir = 0

    def ekle(self, simdi, sinif_no, sinif, detay="", telefon=False, uyukluyor=False):
        """Saniyede birkaç kez çağrılır; her saniye için çoğunluk etiketi yazılır."""
        sn = int(simdi)
        if self._saniye is not None and sn != self._saniye:
            self._yaz()
        self._saniye = sn
        self._oylar[sinif_no] += 1
        self._son[sinif_no] = (sinif, detay, telefon, uyukluyor)

    def _yaz(self):
        if not self._oylar:
            return
        no = self._oylar.most_common(1)[0][0]
        sinif, detay, telefon, uyku = self._son[no]
        self._yazici.writerow({
            "zaman": datetime.fromtimestamp(self._saniye).isoformat(timespec="seconds"),
            "saniye": self._saniye - int(self.baslangic),
            "sinif_no": no, "sinif": sinif, "detay": detay,
            "telefon": int(bool(telefon)), "uyukluyor": int(bool(uyku)),
        })
        self._dosya.flush()
        self.satir += 1
        self._oylar.clear()
        self._son.clear()

    def kapat(self):
        self._yaz()
        self._dosya.close()
        if self.satir == 0:          # hiç veri yoksa boş dosya bırakma
            self.yol.unlink(missing_ok=True)
            return None
        return self.yol
