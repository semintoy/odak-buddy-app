"""Oturum raporu: sayılar (analiz.py) + kaynak parçaları (rag.py) + local dil modeli (Ollama).

Haftalık planla aynı yöntem (koc/ipucu.py):
- Sayıları ve oturumun değerlendirmesini (iyi giden / geliştirilecek) Python yazar.
- Dil modeli oturumun ana sorununa göre kaynaklı ipuçlarını yazar (üretken yapay zeka).
  Modele sayı verilmez, cevap kısa JSON'dur: sayı uydurmaz, tekrar etmez, hızlı gelir.

Kullanım:  python -m koc.rapor            -> en son oturum
           python -m koc.rapor dosya.csv  -> belirli oturum"""
import json
import sys
from datetime import datetime
from pathlib import Path

from koc import analiz, ipucu, rag


def _dusus(o):
    """İlk ve son 10 dakikalık dilim arasındaki odak düşüşü (puan). 3'ten az dilim varsa 0."""
    d = o["dilimler"]
    return d[0]["odak_yuzde"] - d[-1]["odak_yuzde"] if len(d) > 2 else 0


def ana_sorun(o):
    """Oturumun en belirgin sorunu: (dil modeline verilecek sayısız metin, kaynaklarda aranacak sözler).
    İpucu ve kaynak araması aynı soruna dayanır; böylece ipuçları konudan sapmaz."""
    if o["telefon_sayisi"]:
        return "çalışırken telefona dalmak", "telefon bildirim dikkat dağınıklığı mesaj sosyal medya"
    if o["uyuklama_sayisi"]:
        return "çalışırken uykunun gelmesi ve yorulmak", "yorgunluk uyku mola dinlenme"
    if _dusus(o) >= 15:
        return "oturumun sonuna doğru yorulup odağın düşmesi", "zamanla düşen odak yorgunluk mola"
    if o["mola_sayisi"] == 0 and o["toplam_sn"] > 50 * 60:
        return "uzun süre hiç mola vermeden çalışmak", "mola göz yorgunluğu 20-20-20"
    if o["en_uzun_odak_sn"] < 20 * 60:
        return "uzun süre kesintisiz odaklanamamak", "kısa odak süresi pomodoro kesinti"
    if o["dikkat_dagilma_sayisi"]:
        return "dikkatin ara ara başka yere kayması", "dikkat dağılması odaklanma ortam derin çalışma"
    return "iyi giden odağı sürdürmek ve alışkanlık haline getirmek", "derin çalışma odak sürdürme alışkanlık"


def degerlendirme(o):
    """Python'un sayılardan kurduğu iki cümle: iyi giden ve geliştirilecek."""
    if o["masada_sn"] == 0:
        return ("Oturum kaydedildi.",
                "Kamera seni masada hiç görmedi; kameranın yüzünü gördüğünden ve ışığın yeterli olduğundan emin ol.")
    if o["toplam_sn"] < 5 * 60:
        return (f"{analiz.dk(o['masada_sn'])} masadaydın, odağın %{o['odak_yuzde_masadayken']}.",
                f"Oturum çok kısa ({analiz.dk(o['toplam_sn'])}); anlamlı bir rapor için en az 10-15 dakika çalış.")
    if o["sure_sn"][1] == 0:
        return (f"{analiz.dk(o['masada_sn'])} masada kaldın.",
                "Bu oturumda odaklı an görülmedi; ekrana bakarken kameranın yüzünü net gördüğünden emin ol.")
    if len(o["dilimler"]) > 1:
        en_iyi = max(o["dilimler"], key=lambda d: d["odak_yuzde"])
        iyi = f"{en_iyi['baslangic']} diliminde odağın %{en_iyi['odak_yuzde']} ile oturumun en yüksek seviyesindeydi."
    elif o["en_uzun_odak_sn"] >= 60:
        iyi = (f"{analiz.dk(o['en_uzun_odak_sn'])} kesintisiz odaklandın "
               f"({o['en_uzun_odak_baslangic']} başladı).")
    else:
        iyi = f"Masadayken odağın %{o['odak_yuzde_masadayken']} oldu."

    d = o["dilimler"]
    if o["telefon_sayisi"]:
        gel = f"Telefona {o['telefon_sayisi']} kez daldın, toplam {analiz.dk(o['telefon_toplam_sn'])}."
    elif o["uyuklama_sayisi"]:
        gel = f"{o['uyuklama_sayisi']} kez uyuklama belirtisi görüldü; dinlenmiş çalışmak odağı artırır."
    elif _dusus(o) >= 15:
        gel = f"Odağın oturum başında %{d[0]['odak_yuzde']} iken sonunda %{d[-1]['odak_yuzde']} oldu."
    elif o["mola_sayisi"] == 0 and o["toplam_sn"] > 50 * 60:
        gel = f"{analiz.dk(o['toplam_sn'])} boyunca hiç mola vermedin."
    elif o["dikkat_dagilma_sayisi"]:
        gel = f"Dikkatin {o['dikkat_dagilma_sayisi']} kez dağıldı."
    else:
        gel = "Belirgin bir sorun yok; en uzun odak süreni biraz daha uzatmayı deneyebilirsin."
    return iyi, gel


def hazirla(yol):
    """Raporun tüm parçaları sözlük olarak (panel bunu kullanır). Oturumda kayıt yoksa None."""
    yol = Path(yol)
    o = analiz.ozet(yol)
    if not o.get("toplam_sn"):
        return None
    sorun, arama = ana_sorun(o)
    parcalar = rag.ara(arama)
    iyi, gel = degerlendirme(o)
    ipuclari, llm_hata = ipucu.uret(sorun, parcalar, arama)
    return {
        "oturum": yol.stem, "tarih": f"{datetime.now():%d.%m.%Y %H:%M}",
        "ozet": o, "sayilar_metni": analiz.ozet_metni(o),
        "iyi_giden": iyi, "gelistirilecek": gel, "sorun": sorun,
        "ipuclari": ipuclari, "llm_hata": llm_hata,
        "kaynaklar": ipucu.kaynak_listesi(parcalar),
    }


def markdown(v):
    koc = [f"Bu oturumun odak noktası: {v['sorun']}.", ""] + ipucu.md(v["ipuclari"])
    if v["llm_hata"]:
        koc.append(f"({v['llm_hata']})")
    kaynakca = [f"[{k['no']}] {k['baslik']} / {k['bolum']}. {k['kaynak']}" for k in v["kaynaklar"]]
    return "\n".join([
        "# Odak Buddy oturum raporu", "", "## Sayılar (Python hesapladı)", v["sayilar_metni"], "",
        "## Değerlendirme (Python, sayılardan)", f"- İyi giden: {v['iyi_giden']}",
        f"- Geliştirilecek: {v['gelistirilecek']}", "",
        "## Koçun ipuçları (üretken yapay zeka, local)", *koc, "",
        "## Kaynaklar (RAG)", *kaynakca, ""])


def rapor_yolu(yol, uzanti=".json"):
    yol = Path(yol)
    return yol.with_name(yol.stem + "_rapor" + uzanti)


def olustur(yol, yazdir=True):
    """Raporu hazırlar, .md ve .json olarak oturumun yanına kaydeder."""
    v = hazirla(yol)
    if v is None:
        if yazdir:
            print("Bu oturumda kayıt yok.")
        return None
    metin = markdown(v)
    rapor_yolu(yol, ".md").write_text(metin, encoding="utf-8")
    rapor_yolu(yol).write_text(json.dumps(v, ensure_ascii=False), encoding="utf-8")
    if yazdir:
        print(metin)
        print(f"\n[rapor kaydedildi] {rapor_yolu(yol, '.md')}")
    return v


def main():
    if len(sys.argv) > 1:
        yol = Path(sys.argv[1])
    else:
        dosyalar = analiz.oturumlari_bul()
        if not dosyalar:
            sys.exit("Hiç oturum yok. Önce 8_KOCLU_CANLI.bat ile bir oturum yap "
                     "ya da 10_ORNEK_VERI.bat ile örnek veri oluştur.")
        yol = dosyalar[0]
    olustur(yol)


if __name__ == "__main__":
    main()
