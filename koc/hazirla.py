"""Koçu önceden hazırlar (bir kere, kurulumda): RAG indeksi, raporun/planın aradığı sorguların vektörleri
ve her sorun için yerel dil modelinin yazdığı ipuçları önbelleğe alınır. Sonra raporlar saniyeler içinde çıkar.

Kaynak notları (koc/kaynaklar) ya da dil modeli değişirse yeniden çalıştır; değişmeyenler atlanır.
Kullanım:  python -m koc.hazirla"""
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from koc import ayarlar, ipucu, ollama, rag  # noqa: E402


def sorunlar():
    """rapor.py ve plan.py'deki ana_sorun() içindeki (sorun, arama) çiftleri."""
    ciftler = []
    for dosya in ("rapor.py", "plan.py"):
        metin = (ayarlar.KOC_DIR / dosya).read_text(encoding="utf-8")
        for sorun, arama in re.findall(r'return "([^"]+)", "([^"]+)"', metin):
            if (sorun, arama) not in ciftler:
                ciftler.append((sorun, arama))
    return ciftler


def main():
    if ollama.calisiyor_mu() is None:
        sys.exit("Ollama açık değil. Ollama uygulamasını başlatıp tekrar dene.")
    t0 = time.time()
    print(f"Dil modeli: {ayarlar.LLM_MODEL}, embedding: {ayarlar.EMBED_MODEL}")
    rag.indeks()
    ciftler = sorunlar()
    taslaklar = []
    for i, (sorun, arama) in enumerate(ciftler, 1):
        t = time.time()
        parcalar = rag.ara(arama)
        ipuclari, hata = ipucu.uret(sorun, parcalar, arama)
        print(f"[{i}/{len(ciftler)}] {sorun} ({time.time() - t:.0f} sn)" + (f" | {hata}" if hata else ""), flush=True)
        for x in ipuclari:
            isaret = {"insan": "+", "yz": "*", "kaynak": "-"}[x["kim"]]
            print(f"      {isaret} {x['metin']}")
            taslaklar.append((x["kaynak_cumle"], x["yazilan"]))
    yeni = ipucu.duzenleme_dosyasini_guncelle(taslaklar)
    print(f"\nHazır ({time.time() - t0:.0f} sn).  + senin yazdığın/onayladığın   - kitaptaki cümle")
    if yeni:
        print(f"{yeni} yeni ipucu IPUCLARI_DUZENLE.txt dosyasına eklendi: 14_IPUCLARI_DUZENLE.bat ile açıp doldur.")


if __name__ == "__main__":
    main()
