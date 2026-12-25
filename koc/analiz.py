"""Oturum CSV'sinden sayıları çıkarır. Sayıları PYTHON hesaplar, dil modeli sadece yorumlar
(böylece model sayı uyduramaz)."""
import csv
import re
from datetime import datetime, timedelta
from pathlib import Path

from koc import ayarlar


def _gecerli(yol):
    """Klasore dusen baska csv dosyalari (adi oturum bicimine uymayan) yok sayilir."""
    if not re.fullmatch(r"[A-Za-z0-9_]+_\d{8}_\d{6}", yol.stem):
        return False
    try:
        baslangic_zamani(yol)
        return True
    except ValueError:
        return False


def oturumlari_bul(gun=None):
    """En yeniden eskiye oturum dosyaları. gun verilirse son N günün oturumları."""
    dosyalar = sorted((p for p in ayarlar.OTURUM_DIR.glob("*.csv") if _gecerli(p)), key=baslangic_zamani, reverse=True)
    if gun is None:
        return dosyalar
    sinir = datetime.now() - timedelta(days=gun)
    return [p for p in dosyalar if baslangic_zamani(p) >= sinir]


def kullanilacak_oturumlar(gun=7):
    """Haftalık hesaplar için oturumlar. Örnek veri de sayılır; ekranda "örnek veri içerir" uyarısı çıkar,
    kullanıcı Geçmiş sayfasından örnekleri silebilir."""
    dosyalar = oturumlari_bul(gun)
    return dosyalar


def baslangic_zamani(yol):
    tarih = "_".join(Path(yol).stem.split("_")[-2:])
    return datetime.strptime(tarih, "%Y%m%d_%H%M%S")


_OKUNAN = {}   # yol -> (değişme zamanı, boyut, satırlar): MCP/panel aynı dosyayı tekrar tekrar ayrıştırmasın


def oku(yol):
    """Oturum satırları. Program aniden kapanırsa son satır yarım kalabilir: bozuk satırlar atlanır.
    Dosya değişmediyse önceki okuma kullanılır (çağıran listeyi değiştirmemeli)."""
    try:
        st = Path(yol).stat()
        imza = (st.st_mtime_ns, st.st_size)
    except OSError:
        imza = None
    onceki = _OKUNAN.get(str(yol))
    if imza and onceki and onceki[0] == imza:
        return onceki[1]
    satirlar = _oku(yol)
    if imza:
        _OKUNAN[str(yol)] = (imza, satirlar)
    return satirlar


def _oku(yol):
    satirlar = []
    with open(yol, encoding="utf-8", errors="replace") as f:
        for r in csv.DictReader(f):
            try:
                satirlar.append(dict(r, sinif_no=int(r["sinif_no"]), telefon=int(r.get("telefon") or 0),
                                     uyukluyor=int(r.get("uyukluyor") or 0),
                                     zaman=datetime.fromisoformat(r["zaman"])))
            except (KeyError, TypeError, ValueError):
                continue
    return [r for r in satirlar if r["sinif_no"] in ayarlar.SINIF_ADI]


def _bloklar(satirlar):
    """Art arda aynı durumdaki saniyeleri bloklara böler: [(sinif_no, baslangic, sure_sn, satirlar)]."""
    bloklar = []
    for r in satirlar:
        if bloklar and bloklar[-1][0] == r["sinif_no"]:
            bloklar[-1][2] += 1
            bloklar[-1][3].append(r)
        else:
            bloklar.append([r["sinif_no"], r["zaman"], 1, [r]])
    return bloklar


def dk(sn):
    if sn >= 3600:
        return f"{sn // 3600} sa {sn % 3600 // 60} dk"
    return f"{sn // 60} dk {sn % 60} sn" if sn >= 60 else f"{sn} sn"


def ozet(yol):
    satirlar = oku(yol)
    toplam = len(satirlar)
    if toplam == 0:
        return {"oturum": Path(yol).stem, "toplam_sn": 0}
    sayac = {no: sum(1 for r in satirlar if r["sinif_no"] == no) for no in ayarlar.SINIF_ADI}
    masada = toplam - sayac[4]
    bloklar = _bloklar(satirlar)
    odak_bloklari = [b for b in bloklar if b[0] == 1]
    daginik = [b for b in bloklar if b[0] in (2, 3) and b[2] >= ayarlar.DAGINIKLIK_MIN_SN]
    telefon = [b for b in bloklar if b[0] == 3 and b[2] >= ayarlar.DAGINIKLIK_MIN_SN
               and any(r["telefon"] for r in b[3])]
    uyku = [b for b in bloklar if b[0] == 3 and any(r["uyukluyor"] for r in b[3])]
    molalar = [b for b in bloklar if b[0] == 4 and b[2] >= 30]
    en_uzun = max(odak_bloklari, key=lambda b: b[2], default=None)

    # 10 dakikalık dilimlere göre odak yüzdesi (yorgunluk eğrisi)
    dilimler = []
    for i in range(0, toplam, 600):
        parca = [r for r in satirlar[i:i + 600] if r["sinif_no"] != 4]
        if parca and (len(satirlar[i:i + 600]) >= 180 or i == 0):   # 3 dk'dan kısa son dilim yanıltır, atla
            dilimler.append({"baslangic": satirlar[i]["zaman"].strftime("%H:%M"),
                             "odak_yuzde": round(100 * sum(r["sinif_no"] == 1 for r in parca) / len(parca))})
    return {
        "oturum": Path(yol).stem,
        "ornek_veri": Path(yol).name.startswith("ornek_"),
        "baslangic": satirlar[0]["zaman"].strftime("%d.%m.%Y %H:%M"),
        "bitis": satirlar[-1]["zaman"].strftime("%H:%M"),
        "toplam_sn": toplam,
        "masada_sn": masada,
        "sure_sn": sayac,
        "odak_yuzde_masadayken": round(100 * sayac[1] / masada) if masada else 0,
        "en_uzun_odak_sn": en_uzun[2] if en_uzun else 0,
        "en_uzun_odak_baslangic": en_uzun[1].strftime("%H:%M") if en_uzun else "",
        "dikkat_dagilma_sayisi": len(daginik),
        "dikkat_dagilma_anlari": [b[1].strftime("%H:%M") for b in daginik][:15],
        "telefon_sayisi": len(telefon),
        "telefon_toplam_sn": sum(b[2] for b in telefon),
        "uyuklama_sayisi": len(uyku),
        "mola_sayisi": len(molalar),
        "dilimler": dilimler,
    }


def ozet_metni(o):
    """İnsan (ve dil modeli) için düz Türkçe özet."""
    if not o.get("toplam_sn"):
        return "Bu oturumda kayıt yok."
    s = o["sure_sn"]
    satirlar = [
        f"Oturum: {o['baslangic']} - {o['bitis']}" + ("  (ÖRNEK VERİ)" if o.get("ornek_veri") else ""),
        f"Toplam süre: {dk(o['toplam_sn'])}, masada: {dk(o['masada_sn'])}",
        f"Odaklı: {dk(s[1])} (masadayken %{o['odak_yuzde_masadayken']})",
        f"Başka yere bakma: {dk(s[2])}",
        f"Aşağı bakma / telefon / uyku: {dk(s[3])}",
        f"Masada değil: {dk(s[4])}",
        f"En uzun kesintisiz odak: {dk(o['en_uzun_odak_sn'])}"
        + (f" ({o['en_uzun_odak_baslangic']} başladı)" if o['en_uzun_odak_baslangic'] else ""),
        f"Dikkat dağılması ({ayarlar.DAGINIKLIK_MIN_SN} sn ve üzeri): {o['dikkat_dagilma_sayisi']} kez"
        + (f", saatler: {', '.join(o['dikkat_dagilma_anlari'])}" if o['dikkat_dagilma_anlari'] else ""),
        f"Telefon (YOLO gördü): {o['telefon_sayisi']} kez, toplam {dk(o['telefon_toplam_sn'])}",
        f"Uyuklama belirtisi: {o['uyuklama_sayisi']} kez",
        f"30 sn+ masadan kalkma (mola): {o['mola_sayisi']} kez",
    ]
    if len(o["dilimler"]) > 1:
        satirlar.append("10 dakikalık dilimlerde odak: " +
                        ", ".join(f"{d['baslangic']} %{d['odak_yuzde']}" for d in o["dilimler"]))
    return "\n".join(satirlar)


def zaman_cizgisi(yol, en_fazla=400):
    """Oturumun durum blokları (grafik için): [{"no", "bas_sn", "sure_sn", "saat"}]. Çok kısa bloklar,
    en fazla `en_fazla` blok kalacak şekilde komşusuna katılır (çizimde 1 sn'lik çizgiler görünmez)."""
    satirlar = oku(yol)
    if not satirlar:
        return []
    t0 = satirlar[0]["zaman"]
    bloklar = [{"no": b[0], "bas_sn": int((b[1] - t0).total_seconds()), "sure_sn": b[2],
                "saat": b[1].strftime("%H:%M:%S")} for b in _bloklar(satirlar)]
    esik = 2
    while len(bloklar) > en_fazla:
        yeni = []
        for b in bloklar:
            if yeni and (b["sure_sn"] < esik or yeni[-1]["no"] == b["no"]):
                yeni[-1]["sure_sn"] = b["bas_sn"] + b["sure_sn"] - yeni[-1]["bas_sn"]
            else:
                yeni.append(dict(b))
        bloklar, esik = yeni, esik * 2
    return bloklar


def saatlik_odak(gun=7, yollar=None):
    """Son N günde günün saatlerine göre odak yüzdesi (masadayken)."""
    saat = {}
    for yol in (yollar if yollar is not None else oturumlari_bul(gun)):
        for r in oku(yol):
            if r["sinif_no"] == 4:
                continue
            h = r["zaman"].hour
            t, o = saat.get(h, (0, 0))
            saat[h] = (t + 1, o + (r["sinif_no"] == 1))
    return {f"{h:02d}:00": {"odak_yuzde": round(100 * o / t), "dakika": t // 60}
            for h, (t, o) in sorted(saat.items()) if t >= 60}
