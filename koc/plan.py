"""Haftalık çalışma planı (üretken yapay zeka).

1) Python son 7 günün oturumlarından sayıları hesaplar (en verimli saatler, günler, tipik odak süresi ...).
   Gerçek oturum varsa sadece gerçek oturumlar kullanılır; örnek veri karışmaz.
2) Python bu sayılardan PLAN İSKELETİNİ, her gün için de O GÜNÜN kendi verisinden ayrı SAAT ÇİZELGESİNİ çıkarır
   (geçen haftanın aynı günündeki en iyi saat, en uzun odak, odak oranı). O gün veri yoksa genel iskelet kullanılır.
   Böylece plandaki her sayının bir dayanağı olur; küçük dil modeli saat uyduramaz.
3) RAG: haftanın ana sorununa göre kaynak notlardan ilgili parçalar bulunur.
4) Local dil modeli (Ollama) ana soruna göre kaynaklı ipuçlarını YAZAR (üretken yapay zeka, koc/ipucu.py).
5) Kontrol: modele sayı verilmez; kaynakta olmayan sayı içeren ya da tekrar eden ipuçları atılır.

hazirla() sonucu sözlük olarak verir (panel bunu kullanır); olustur() ayrıca .md ve .json kaydeder.
Kullanım:  python -m koc.plan          (12_HAFTALIK_PLAN.bat)"""
import json
import statistics
from datetime import datetime, timedelta

from koc import analiz, ayarlar, ipucu, rag

GUNLER = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
GUN_KISA = ["Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"]
SATIR = "\n"


def haftanin_sayilari(gun=7):
    """Son N günün oturumlarından plan için gereken sayılar. Hepsi Python'da hesaplanır."""
    yollar = analiz.kullanilacak_oturumlar(gun)
    ozetler = [(y, o) for y, o in ((y, analiz.ozet(y)) for y in yollar) if o.get("toplam_sn")]
    if not ozetler:
        return None
    masada = sum(o["masada_sn"] for _, o in ozetler)
    odak = sum(o["sure_sn"][1] for _, o in ozetler)
    saatlik = analiz.saatlik_odak(gun, [y for y, _ in ozetler])
    saat = {h: v for h, v in saatlik.items() if v["dakika"] >= 10} or saatlik   # az veride eşiği düşür
    sirali = sorted(saat.items(), key=lambda kv: kv[1]["odak_yuzde"], reverse=True)

    gunluk = {}
    for yol, o in ozetler:
        g = analiz.baslangic_zamani(yol).weekday()
        t, f = gunluk.get(g, (0, 0))
        gunluk[g] = (t + o["masada_sn"], f + o["sure_sn"][1])
    gun_yuzde = {GUNLER[g]: round(100 * f / t) for g, (t, f) in sorted(gunluk.items()) if t}

    dusus = [o["dilimler"][0]["odak_yuzde"] - o["dilimler"][-1]["odak_yuzde"]
             for _, o in ozetler if len(o["dilimler"]) > 2]
    return {
        "ornek_veri": any(o.get("ornek_veri") for _, o in ozetler),
        "oturum": len(ozetler),
        "gun_sayisi": len(gunluk),
        "toplam_sn": sum(o["toplam_sn"] for _, o in ozetler),
        "odakli_sn": odak,
        "ort_oturum_sn": round(statistics.mean(o["toplam_sn"] for _, o in ozetler)),
        "odak_yuzde": round(100 * odak / masada) if masada else 0,
        "tipik_en_uzun_odak_sn": round(statistics.median(o["en_uzun_odak_sn"] for _, o in ozetler)),
        "en_iyi_saatler": [(h, v["odak_yuzde"]) for h, v in sirali[:2]],
        "en_zayif_saat": (sirali[-1][0], sirali[-1][1]["odak_yuzde"]) if len(sirali) > 2 else None,
        "saatlik": saatlik,
        "gun_yuzde": gun_yuzde,
        "telefon": sum(o["telefon_sayisi"] for _, o in ozetler),
        "daginik": sum(o["dikkat_dagilma_sayisi"] for _, o in ozetler),
        "uyuklama": sum(o["uyuklama_sayisi"] for _, o in ozetler),
        "mola": sum(o["mola_sayisi"] for _, o in ozetler),
        "ort_odak_dususu": round(statistics.mean(dusus)) if dusus else 0,
    }


def iskelet(s):
    """Sayılardan kural tabanlı plan iskeleti. Dil modeli bunun dışına çıkmamalı."""
    blok = int(min(50, max(15, 5 * round(s["tipik_en_uzun_odak_sn"] / 60 / 5))))
    return {
        "blok_dk": blok,
        "mola_dk": 5 if blok <= 30 else 10,
        "uzun_mola": "4 bloktan sonra 15-30 dk",
        "saatler": sorted(h for h, _ in s["en_iyi_saatler"]),
        "kacinilacak_saat": s["en_zayif_saat"][0] if s["en_zayif_saat"] else None,
        "gunluk_blok": max(2, min(6, round(s["toplam_sn"] / max(s["gun_sayisi"], 1) / 60 / blok))),
        "telefon_kurali": s["telefon"] > 0,
    }


def sayilar_metni(s):
    satir = [
        f"Oturum sayısı: {s['oturum']}" + (" (ÖRNEK VERİ)" if s["ornek_veri"] else ""),
        f"Toplam çalışma: {analiz.dk(s['toplam_sn'])}, oturum başına ortalama {analiz.dk(s['ort_oturum_sn'])}",
        f"Masadayken odak: %{s['odak_yuzde']}",
        f"Tipik en uzun kesintisiz odak: {analiz.dk(s['tipik_en_uzun_odak_sn'])}",
    ]
    if s["en_iyi_saatler"]:
        satir.append("En verimli saatler: " + ", ".join(f"{h} (%{y})" for h, y in s["en_iyi_saatler"]))
    if s["en_zayif_saat"]:
        satir.append(f"En zayıf saat: {s['en_zayif_saat'][0]} (%{s['en_zayif_saat'][1]})")
    if s["gun_yuzde"]:
        satir.append("Günlere göre odak: " + ", ".join(f"{g} %{y}" for g, y in s["gun_yuzde"].items()))
    satir += [f"Telefona dalma: {s['telefon']} kez, dikkat dağılması: {s['daginik']} kez",
              f"Uyuklama belirtisi: {s['uyuklama']} kez, 30 sn+ mola: {s['mola']} kez",
              f"Oturum içinde odak düşüşü (ilk ve son 10 dk farkı, ortalama): {s['ort_odak_dususu']} puan"]
    return SATIR.join(satir)


def iskelet_metni(p):
    satir = [f"Çalışma bloğu: {p['blok_dk']} dk, arada {p['mola_dk']} dk mola, {p['uzun_mola']} uzun mola",
             f"Günde {p['gunluk_blok']} blok",
             "Zor işler için saatler: " + (", ".join(p["saatler"]) or "09:00")]
    if p["kacinilacak_saat"]:
        satir.append(f"Zor işten kaçınılacak saat: {p['kacinilacak_saat']} (kolay işler ya da mola)")
    if p["telefon_kurali"]:
        satir.append("Telefon kuralı gerekli (geçen hafta telefona dalındı)")
    return SATIR.join(satir)


def gunluk_sayilar(gun=7):
    """Haftanın her günü (0=Pazartesi ... 6=Pazar) için O GÜNÜN kendi sayıları.
    Gün gün program bu sayılardan kurulur; o gün hiç çalışılmadıysa gün sözlükte yer almaz."""
    gruplar = {}
    for y in analiz.kullanilacak_oturumlar(gun):
        o = analiz.ozet(y)
        if o.get("toplam_sn"):
            gruplar.setdefault(analiz.baslangic_zamani(y).weekday(), []).append((y, o))
    sonuc = {}
    for g, liste in gruplar.items():
        masada = sum(o["masada_sn"] for _, o in liste)
        odak = sum(o["sure_sn"][1] for _, o in liste)
        saatlik = analiz.saatlik_odak(gun, [y for y, _ in liste])
        sirali = sorted(saatlik.items(), key=lambda kv: (kv[1]["odak_yuzde"], kv[1]["dakika"]), reverse=True)
        ilk = min(analiz.baslangic_zamani(y) for y, _ in liste)
        sonuc[g] = {
            "tarih": f"{ilk:%d.%m}",
            "oturum": len(liste),
            "toplam_sn": sum(o["toplam_sn"] for _, o in liste),
            "odak_yuzde": round(100 * odak / masada) if masada else 0,
            "en_uzun_odak_sn": max(o["en_uzun_odak_sn"] for _, o in liste),
            "telefon": sum(o["telefon_sayisi"] for _, o in liste),
            "en_iyi_saatler": [h for h, _ in sirali[:2]],
            "en_iyi_yuzde": sirali[0][1]["odak_yuzde"] if sirali else None,
            "en_zayif_saat": sirali[-1][0] if len(sirali) > 2 else None,
            "ilk_saat": f"{ilk:%H}:00",
        }
    return sonuc


def _bloklari_kur(saatler, adet_toplam, blok_dk, mola_dk):
    """Blokları başlangıç saatlerine eşit dağıtır; çakışmaları kaydırır."""
    kalan, bloklar, son_bitis = adet_toplam, [], None
    for i, saat in enumerate(saatler):
        adet = -(-kalan // (len(saatler) - i))          # yukarı yuvarla
        kalan -= adet
        t = datetime.strptime(saat, "%H:%M")
        if son_bitis and t < son_bitis:
            t = son_bitis
        for _ in range(adet):
            bitis = t + timedelta(minutes=blok_dk)
            mola = bitis + timedelta(minutes=mola_dk)
            bloklar += [{"bas": f"{t:%H:%M}", "bit": f"{bitis:%H:%M}", "tur": "calisma"},
                        {"bas": f"{bitis:%H:%M}", "bit": f"{mola:%H:%M}", "tur": "mola"}]
            t = son_bitis = mola
    return bloklar


def gun_plani(g, d, p, tarih):
    """Bir günün programı. d: o günün geçen haftaki sayıları (yoksa None), p: haftanın genel iskeleti."""
    ad = GUNLER[g]
    if d is None:
        blok, adet = p["blok_dk"], p["gunluk_blok"]
        saatler, kacin, onceki = (p["saatler"] or ["09:00"]), p["kacinilacak_saat"], None
        neden = f"Geçen {ad} çalışmadın; bu günü haftanın genel ortalamasından kurdum."
    else:
        blok = int(min(50, max(15, 5 * round(d["en_uzun_odak_sn"] / 60 / 5))))
        neden = [f"Geçen {ad} ({d['tarih']}) {analiz.dk(d['toplam_sn'])} çalıştın, odağın %{d['odak_yuzde']}.",
                 f"En uzun kesintisiz odağın {analiz.dk(d['en_uzun_odak_sn'])}, bloklar {blok} dk."]
        if d["odak_yuzde"] < 60 and blok > 15:
            blok -= 5
            neden.append(f"O gün zorlandın, bloklar {blok} dk'ya kısaltıldı.")
        adet = round(d["toplam_sn"] / 60 / blok)
        if d["odak_yuzde"] >= 75:
            adet += 1
            neden.append("Odağın iyiydi, bir blok fazladan eklendi.")
        adet = max(2, min(6, adet))
        saatler = sorted(d["en_iyi_saatler"]) or [d["ilk_saat"]]
        if d["en_iyi_saatler"]:
            neden.append(f"En iyi saatin {d['en_iyi_saatler'][0]} (%{d['en_iyi_yuzde']}), program oradan başlıyor.")
        else:
            neden.append(f"O gün {d['ilk_saat']} civarı çalıştın, program o saatte başlıyor.")
        kacin, onceki = d["en_zayif_saat"], d["odak_yuzde"]
        neden = " ".join(neden)
    mola = 5 if blok <= 30 else 10
    return {
        "gun": ad, "kisa": GUN_KISA[g], "tarih": f"{tarih:%d.%m}", "g": g,
        "kaynak": "genel" if d is None else "veri",
        "gecen_odak": onceki,
        "blok_dk": blok, "mola_dk": mola, "blok_sayisi": adet, "toplam_dk": blok * adet,
        "kacinilacak": kacin,
        "telefon": bool(d and d["telefon"]),
        "neden": neden,
        "bloklar": _bloklari_kur(saatler, adet, blok, mola),
    }


def cizelge(p, gunluk=None, bugun=None):
    """Gelecek haftanın 7 günü için AYRI ayrı program (Python, her günün kendi verisinden)."""
    bugun = bugun or datetime.now()
    pazartesi = (bugun + timedelta(days=7 - bugun.weekday())).date()
    gunluk = gunluk or {}
    gunler = [gun_plani(g, gunluk.get(g), p, pazartesi + timedelta(days=g)) for g in range(7)]
    notlar = []
    if p["telefon_kurali"]:
        notlar.append("Çalışma bloklarında telefon görüş alanının dışında, bildirimler kapalı.")
    notlar.append("Programdaki saatler aralarda boşluk bırakıyor: kolay işler, yemek ve hareket için.")
    baslik = f"Gelecek haftanın ders programı ({pazartesi:%d.%m} - {pazartesi + timedelta(days=6):%d.%m})"
    return {"baslik": baslik, "gunler": gunler, "notlar": notlar}


def cizelge_metni(c):
    satir = []
    for d in c["gunler"]:
        calisma = ", ".join(f"{b['bas']}-{b['bit']}" for b in d["bloklar"] if b["tur"] == "calisma")
        satir.append(f"- {d['gun']} {d['tarih']}: {d['blok_sayisi']} x {d['blok_dk']} dk "
                     f"(mola {d['mola_dk']} dk, toplam {d['toplam_dk']} dk) | {calisma}")
        satir.append(f"  Neden: {d['neden']}")
    return SATIR.join(satir + [f"- {n}" for n in c["notlar"]])


def degerlendirme(s):
    """Python'un sayılardan kurduğu iki cümle: iyi giden ve geliştirilecek."""
    if s["en_iyi_saatler"]:
        h, y = s["en_iyi_saatler"][0]
        iyi = f"{h} saatinde odağın %{y} ile haftanın en yüksek seviyesindeydi."
    else:
        iyi = f"Masadayken odağın %{s['odak_yuzde']} oldu."
    if s["telefon"]:
        gel = f"Telefona {s['telefon']} kez daldın."
    elif s["ort_odak_dususu"] >= 10:
        gel = f"Oturumların sonunda odağın ortalama {s['ort_odak_dususu']} puan düştü, daha sık mola gerekebilir."
    elif s["daginik"]:
        gel = f"Dikkatin {s['daginik']} kez dağıldı; bunu azaltmak bir sonraki adım."
    else:
        gel = "Belirgin bir sorun yok; çalışma bloklarını biraz uzatmayı deneyebilirsin."
    return iyi, gel


def ana_sorun(s):
    """Haftanın en belirgin sorunu: (dil modeline verilecek sayısız metin, kaynaklarda aranacak sözler)."""
    if s["telefon"] >= max(s["oturum"], 2):
        return "çalışırken sık sık telefona dalmak", "telefon bildirim dikkat dağınıklığı mesaj sosyal medya"
    if s["ort_odak_dususu"] >= 10 or s["uyuklama"]:
        return "oturumun sonuna doğru yorulup odağın düşmesi", "zamanla düşen odak yorgunluk mola"
    if s["tipik_en_uzun_odak_sn"] < 20 * 60:
        return "uzun süre kesintisiz odaklanamamak", "kısa odak süresi pomodoro kesinti"
    if s["daginik"]:
        return "dikkatin ara ara başka yere kayması", "dikkat dağılması odaklanma ortam derin çalışma"
    return "iyi giden odağı sürdürmek ve alışkanlık haline getirmek", "derin çalışma odak sürdürme alışkanlık"


def hazirla(gun=7):
    """Planın tüm parçaları sözlük olarak. Oturum yoksa None."""
    s = haftanin_sayilari(gun)
    if s is None:
        return None
    p = iskelet(s)
    c = cizelge(p, gunluk_sayilar(gun))
    sorun, arama = ana_sorun(s)
    parcalar = rag.ara(arama)
    iyi, gel = degerlendirme(s)
    ipuclari, llm_hata = ipucu.uret(sorun, parcalar, arama)
    return {
        "tarih": f"{datetime.now():%d.%m.%Y %H:%M}",
        "sayilar": s, "iskelet": p,
        "cizelge": c,
        "iyi_giden": iyi, "gelistirilecek": gel, "sorun": sorun,
        "ipuclari": ipuclari, "llm_hata": llm_hata,
        "kaynaklar": ipucu.kaynak_listesi(parcalar),
    }


def markdown(v):
    s, p, c = v["sayilar"], v["iskelet"], v["cizelge"]
    koc = [f"Bu haftanın odak noktası: {v['sorun']}.", ""] + ipucu.md(v["ipuclari"])
    if v["llm_hata"]:
        koc.append(f"({v['llm_hata']})")
    kaynakca = [f"[{k['no']}] {k['baslik']} / {k['bolum']}. {k['kaynak']}" for k in v["kaynaklar"]]
    return SATIR.join([
        f"# Odak Buddy haftalık plan ({v['tarih']})", "",
        f"## {c['baslik']}", cizelge_metni(c), "",
        "## Geçen hafta (Python, sayılardan)", f"- İyi giden: {v['iyi_giden']}",
        f"- Geliştirilecek: {v['gelistirilecek']}", "",
        "## Koçun ipuçları (üretken yapay zeka, local)", *koc, "",
        "## Haftanın sayıları (Python hesapladı)", sayilar_metni(s), "",
        "## Plan iskeleti (Python, sayılardan)", iskelet_metni(p), "",
        "## Kaynaklar (RAG)", *kaynakca, ""])


def olustur(gun=7, yazdir=True):
    v = hazirla(gun)
    if v is None:
        mesaj = (f"Son {gun} günde oturum yok. Önce 8_KOCLU_CANLI.bat ile çalış "
                 "ya da 10_ORNEK_VERI.bat ile örnek veri oluştur.")
        if yazdir:
            print(mesaj)
        return None
    ayarlar.PLAN_DIR.mkdir(exist_ok=True)
    ad = f"haftalik_plan_{datetime.now():%Y%m%d_%H%M%S}"
    metin = markdown(v)
    (ayarlar.PLAN_DIR / f"{ad}.md").write_text(metin, encoding="utf-8")
    (ayarlar.PLAN_DIR / f"{ad}.json").write_text(json.dumps(v, ensure_ascii=False), encoding="utf-8")
    if yazdir:
        print(metin)
        print(f"[plan kaydedildi] {ayarlar.PLAN_DIR / (ad + '.md')}")
    return v


def son_plan(uzanti=".md"):
    planlar = sorted(ayarlar.PLAN_DIR.glob(f"haftalik_plan_*{uzanti}")) if ayarlar.PLAN_DIR.exists() else []
    return planlar[-1] if planlar else None


if __name__ == "__main__":
    olustur()
