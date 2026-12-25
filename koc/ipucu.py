"""Kaynaklı ipucu üretimi (üretken yapay zeka). Oturum raporu ve haftalık plan bu kodu ortak kullanır.

Neden böyle: küçük yerel model (qwen2.5:3b) serbest yazınca sayı uydurabiliyor, tekrar ediyor ve
bazen kaynağın tersini önerebiliyor ("telefonu her zaman görebilir ol" gibi). Bu yüzden iş bölündü:
1) SEÇME (Python): RAG'in bulduğu kaynak parçalarından, kullanıcının ana sorununa uyan ÖNERİ cümleleri seçilir.
2) ÜRETME (dil modeli): her öneri, kullanıcıya "sen" diye hitap eden samimi bir cümleye yeniden yazılır.
   Cevap numaralı kısa satırlardır; hızlı gelir.
3) KONTROL (Python): yazılan cümle kaynaktaki önerinin anahtar kelimelerini taşımıyorsa, yeni sayı
   ekliyorsa, çok uzadıysa ya da kaynakta olumlu olan bir fiili olumsuz yaptıysa ("uzatır" -> "uzatmayın")
   atılır ve yerine kaynağın kendi cümlesi konur. Yanlış tavsiye çıkmaz."""
import re

from koc import ollama

SISTEM = """Sen bir odak koçusun. Kitaplardaki edilgen önerileri, arkadaşına söyler gibi kısa ve samimi
Türkçe tavsiyelere çevirirsin.
Kurallar:
- Emir kipi kullan: "koy", "kapat", "bak", "dene", "ayır". "Sen" kelimesiyle BAŞLAMA, "siz" deme.
- Anlamı AYNEN koru: yeni bilgi, yeni öneri ya da sayı ekleme, hiçbir şeyi tersine çevirme.
- Her tavsiye en fazla 2 kısa cümle olsun. Araştırma açıklamalarını at, sadece yapılacak şeyi söyle.
- Öneriler kaç taneyse o kadar tavsiye yaz, aynı sırayla, her biri ayrı satırda ve numaralı (1. 2.).

Örnek:
Öneri: "Çalışma sırasında su içilmeli ve masa düzenli tutulmalıdır."
Tavsiye: "Çalışırken su içmeyi unutma, masanı da düzenli tut."
Öneri: "Uzun oturumlarda göz dinlendirmek için ara ara pencereden dışarı bakılması önerilir."
Tavsiye: "Uzun çalışırken ara ara pencereden dışarı bakıp gözlerini dinlendir."
"""

ONERI = re.compile(r"(m[aâ]l[ıi](d[ıi]r)?\b|mel[ie](d[ie]r)?\b|en etkili|öneril|önerir|daha etkili|"
                   r"başlanabilir|artırılabilir|azaltır|uzatır|yerine|toplu bak)", re.I)
ANLATI = re.compile(r"^(Ward|Stothart|Mark |Ariga|Gloria|Newport|Cirillo|Leroy|Amerikan)", re.I)


GENEL = {"çalış", "dikka", "odakl", "odak", "süres", "uzun"}      # her soruna uyan, ayırt etmeyen kelimeler


def _kokler(metin):
    """Türkçe ekler yüzünden kelimelerin ilk 5 harfi (kök yaklaşığı)."""
    return {k[:5] for k in re.findall(r"\w+", metin.lower()) if len(k) > 3 and not k.isdigit()}


def _cumleler(parca):
    govde = "\n".join(parca["metin"].splitlines()[1:])            # "## başlık" satırı hariç
    # "(ör. her gün ...)" gibi kısaltmalarda bölme: yeni cümle büyük harfle başlamalı
    parcalar = [c.strip() for c in re.split(r"(?<=[.!?])\s+(?=[A-ZÇĞİÖŞÜ])", govde) if c.strip()]
    cumleler = []
    for c in parcalar:
        # "Bu durumda ...", "Bu mümkün değilse ..." ya da çok kısa cümle öncekine bağlıdır: birlikte tut
        if cumleler and (re.match(r"(Bu|Böyle|Bunun|Bunu)\b", c) or len(c) < 60):
            cumleler[-1] += " " + c
        else:
            cumleler.append(c)
    return [c for c in cumleler if len(c) > 25]


def oneri_sec(parcalar, arama, adet=2):
    """Kaynak parçalarından ana soruna en uygun `adet` öneri cümlesi: [(cümle, kaynak_no)]."""
    hedef = _kokler(arama) - GENEL
    adaylar = []
    for no, p in enumerate(parcalar, 1):
        for sira, c in enumerate(_cumleler(p)):
            if ANLATI.match(c):
                continue
            # konu uyumu: cümlenin kelimeleri + (daha ağır) kaynağın başlığı; aynı puanda önce gelen cümle
            puan = len(_kokler(c) & hedef) + 3 * len(_kokler(p["baslik"] + " " + p["bolum"]) & hedef) - sira * 0.05
            adaylar.append((puan, c, no, bool(ONERI.search(c))))
    if sum(a[3] for a in adaylar) >= adet:         # yeterince öneri cümlesi varsa sadece onlar
        adaylar = [a for a in adaylar if a[3]]
    secilen = []
    for puan, c, no, _ in sorted(adaylar, key=lambda x: -x[0]):
        if any(len(_kokler(c) & _kokler(s)) / max(len(_kokler(c) | _kokler(s)), 1) > 0.4 for s, _ in secilen):
            continue
        secilen.append((c, no))
        if len(secilen) == adet:
            break
    return secilen


OLUMSUZ = re.compile(r"^(\w{2,}?)(m[ae])(y[ıi]n|y[ıi]n[ıi]z|z|d[ıi]|s[ıi]n|y[ıi]p|dan|den|mal[ıi]|mel[ie]|y[ae]c[ae]k)?$")
# soneksiz "-ma/-me" ("kapatma", "bakma") olumsuz emir de olabilir isim de; emin olunamazsa kaynağın cümlesi kullanılır


def _anlam_ters_mi(yeni, kaynak_cumle):
    """Kaynakta olumlu geçen bir fiil yazılan cümlede olumsuz olmuşsa True (ör. "uzatır" -> "uzatmayın")."""
    kaynak_kelimeler = re.findall(r"\w+", kaynak_cumle.lower())
    for k in re.findall(r"\w+", yeni.lower()):
        m = OLUMSUZ.match(k)
        if not m or k in kaynak_kelimeler:
            continue
        kok = m.group(1)
        if any(w.startswith(kok) and not OLUMSUZ.match(w) for w in kaynak_kelimeler):   # "koymak" olumlu sayılır
            return True
    return False


def _satirlar(cevap, adet):
    """Modelin cevabını tavsiye satırlarına ayırır. Model bazen "1. ...", bazen "Tavsiye: ..." bazen de
    düz satır yazıyor (qwen2.5:3b numaralamıyordu, bu yüzden 18 Aralık'a kadar hiçbir cevap kullanılamadı)."""
    numarali, duz = [], []
    for satir in cevap.splitlines():
        satir = satir.strip()
        if not satir or "<" in satir:
            continue
        m = re.match(r"^(\d)[.)]\s*(.+)$", satir)
        metin = m.group(2) if m else satir
        metin = re.sub(r"^(Tavsiye|Öneri)\s*\d*\s*:\s*", "", metin, flags=re.I).strip().strip('"“”')
        if not re.search(r"[^\W\d_]{3,}", metin) or re.match(r"^(Öneri|Kullanıcı)", metin):
            continue
        (numarali if m else duz).append(metin)
    return (numarali or duz)[:adet]


YANLIS_HITAP = re.compile(r"\b\w+(m[ae]m|n[ıiuü]z\w{0,3}|y[ıiuü]n)\b", re.I)
# "açmam/yapmam" (1. tekil), "sürenizi/yapın/yapınız" (siz). Yanlış pozitifleri önlemek için yalnızca
# kaynakta OLMAYAN kelimelere bakılır (kaynakta "yöntemdir" gibi kelimeler zaten var).

HAKEM = """Bir öneri cümlesi ve ondan yazılmış bir tavsiye vereceğim. Üç şeyi kontrol et:
1) Tavsiye önerinin anlamını koruyor mu (yeni bilgi yok, anlam tersine dönmemiş, eksik ama yanlış değil)?
2) Tavsiye doğru, anlaşılır Türkçe mi (anlamsız ya da uydurma kelime yok)?
3) Okuyucuya "sen" diye hitap ediyor mu ("siz" değil, "ben" değil)?
Üçü de doğruysa yalnızca EVET, biri bile yanlışsa yalnızca HAYIR yaz."""


def _hakem_onayliyor(yeni, kaynak_cumle):
    """Dil modeli hakem olarak yazılanı denetler (LLM-as-a-judge). Ollama yoksa ya da cevap belirsizse onay yok."""
    try:
        cevap = ollama.sohbet(HAKEM, f"Öneri: {kaynak_cumle}\nTavsiye: {yeni}", sicaklik=0, en_fazla_token=4)
    except Exception:
        return False
    return cevap.strip().upper().startswith("EVET")


def _uygun(yeni, kaynak_cumle):
    """Yeniden yazılan cümle kaynağa sadık mı ve gerçekten tavsiyeye çevrilmiş mi?"""
    if not yeni or len(yeni) > 2 * len(kaynak_cumle) + 40:
        return False
    kaynak_k = set(re.findall(r"\w+", kaynak_cumle.lower()))
    if any(m.group(0).lower() not in kaynak_k for m in YANLIS_HITAP.finditer(yeni)):
        return False
    if len(_kokler(yeni) ^ _kokler(kaynak_cumle)) <= 2:      # kaynağı aynen kopyalamış: çeviri değil
        return False
    if _anlam_ters_mi(yeni, kaynak_cumle):                    # anlamı tersine çevirmiş
        return False
    if set(re.findall(r"\d+", yeni)) - set(re.findall(r"\d+", kaynak_cumle)):
        return False
    kaynak_kok = _kokler(kaynak_cumle)
    return len(_kokler(yeni) & kaynak_kok) / max(len(kaynak_kok), 1) >= 0.3


def kaynak_metni(parcalar):
    return "\n\n".join(f"[{i}] {p['metin']}" for i, p in enumerate(parcalar, 1))


def uret(sorun, parcalar, arama="", adet=2):
    """(ipuçları, hata). İpucu: {"metin", "kaynak", "uretildi"}; uretildi=False ise kaynağın kendi cümlesidir.
    Ollama kapalıysa da ipuçları gelir (kaynağın cümleleri), hata metni dolar."""
    secilen = oneri_sec(parcalar, f"{sorun} {arama}", adet)
    if not secilen:
        return [], "Kaynaklarda bu soruna uygun öneri bulunamadı."
    onbellek = _onbellek_oku()
    # önbellekte "" = daha önce denendi, kontrolden geçemedi: her raporda yeniden denenmez (kaynağın cümlesi)
    yazilan = {c: onbellek.get(_anahtar(c)) for c, _ in secilen}
    hata = None
    onay = onaylananlar() if ollama.ayarlar.IPUCU_ONAY_GEREKLI else None
    # insan onayli cumlesi olan ipucu icin taslak yazdirma: raporda zaten onayli cumle cikar (bekletmesin)
    eksik = [c for c, _ in secilen if yazilan[c] is None and not (onay or {}).get(c)]
    # 1. deneme: eksiklerin hepsi tek istekte; 2. deneme: kontrolden geçmeyen her öneri tek başına
    for deneme, gruplar in ((1, [eksik]), (2, None)):
        if gruplar is None:
            gruplar = [[c] for c in eksik if not yazilan[c]]
        for grup in gruplar:
            if not grup or hata:
                continue
            try:
                yeniler = _yazdir(sorun, grup, sicaklik=0.2 if deneme == 1 else 0.5)
            except ollama.OllamaYok as e:
                hata = f"Yerel yapay zeka kapalı; öneriler kaynaktan aynen alındı. ({e})"
                break
            except (ValueError, AttributeError, KeyError):
                continue
            for c, yeni in zip(grup, yeniler):
                yeni = re.sub(r"^[\"“]?(Sen,?\s+)?", "", yeni).strip().strip('"“”')
                yeni = yeni[:1].upper() + yeni[1:]
                if _uygun(yeni, c) and _hakem_onayliyor(yeni, c):
                    yazilan[c] = yeni
                    onbellek[_anahtar(c)] = yeni
    if not hata:                                   # Ollama kapalıyken "başarısız" diye işaretleme
        for c in eksik:
            onbellek.setdefault(_anahtar(c), yazilan[c] or "")
    _onbellek_yaz(onbellek)
    sonuc = []
    for c, no in secilen:
        yeni = yazilan[c]
        if onay is None:                       # denetim kapalı: yapay zekanın yazdığı doğrudan
            metin, kim = (yeni, "yz") if yeni else (c, "kaynak")
        elif onay.get(c):                      # kullanıcının yazdığı / onayladığı cümle
            metin, kim = onay[c], "insan"
        else:
            metin, kim = c, "kaynak"
        sonuc.append({"metin": metin, "kaynak": no, "uretildi": kim != "kaynak", "kim": kim,
                      "yazilan": yeni or "", "kaynak_cumle": c})
    return sonuc, hata


# --- İnsan denetimi: IPUCLARI_DUZENLE.txt (Not Defteri ile düzenlenir) ---------------------------------
DUZENLE_BASLIK = """# ODAK KOÇU İPUÇLARI: Bu dosyayı Not Defteri ile düzenle, kaydet (Ctrl+S), kapat.
#
# Her ipucunda:
#   KAYNAK   : kitaptaki asıl cümle (DEĞİŞTİRME, eşleştirme için kullanılıyor)
#   YZ TASLAK: yerel yapay zekanın (qwen2.5) yazdığı taslak, sadece fikir için
#   IPUCU    : raporda çıkacak cümle. Sen yaz ya da düzelt. "sen" diye hitap et, kaynağın anlamını koru.
#              BOŞ bırakırsan raporda kitaptaki cümle çıkar.
#
# Yeni kaynak eklenince ya da 7_KOC_KURULUM.bat / python -m koc.hazirla çalışınca yeni ipuçları bu dosyanın
# sonuna eklenir; senin yazdıkların korunur.
"""


def onaylananlar():
    """IPUCLARI_DUZENLE.txt'den {kaynak cümle: kullanıcının yazdığı ipucu} (boş olanlar hariç)."""
    try:
        metin = ollama.ayarlar.IPUCU_DUZENLE.read_text(encoding="utf-8-sig")   # Not Defteri BOM ekleyebilir
    except OSError:
        return {}
    sonuc, kaynak = {}, None
    for satir in metin.splitlines():
        if satir.startswith("KAYNAK"):
            kaynak = satir.split(":", 1)[1].strip()
        elif satir.startswith("IPUCU") and kaynak:
            ipucu = satir.split(":", 1)[1].strip() if ":" in satir else ""
            if ipucu:
                sonuc[kaynak] = ipucu
            kaynak = None
    return sonuc


def duzenleme_dosyasini_guncelle(ciftler):
    """ciftler: [(kaynak cümle, yapay zeka taslağı)]. Dosyada olmayanları sona ekler; kullanıcının yazdığına dokunmaz."""
    yol = ollama.ayarlar.IPUCU_DUZENLE
    try:
        mevcut = yol.read_text(encoding="utf-8-sig")
    except OSError:
        mevcut = DUZENLE_BASLIK
    var = {s.split(":", 1)[1].strip() for s in mevcut.splitlines() if s.startswith("KAYNAK")}
    no = sum(1 for s in mevcut.splitlines() if s.startswith("[")) + 1
    ekler = []
    for kaynak, taslak in ciftler:
        if kaynak in var:
            continue
        var.add(kaynak)
        ekler.append(f"\n[{no}]\nKAYNAK   : {kaynak}\nYZ TASLAK: {taslak or '(yapay zeka uygun bir cümle yazamadı)'}\nIPUCU    : \n")
        no += 1
    if ekler or not yol.exists():
        yol.write_text(mevcut.rstrip("\n") + "\n" + "".join(ekler), encoding="utf-8")
    return len(ekler)


def _yazdir(sorun, oneriler, sicaklik):
    """Dil modeline önerileri tavsiyeye çevirtir; satır listesi döner."""
    liste = "\n".join(f"{i}. {c}" for i, c in enumerate(oneriler, 1))
    istem = f"Kullanıcının sorunu: {sorun}\n\nÖneriler:\n{liste}"
    # JSON şeması kullanılmıyor: şemalı üretimde Türkçe harfle başlayan cümleler bozuluyor ("Ç" -> "T")
    cevap = ollama.sohbet(SISTEM, istem, sicaklik=sicaklik, en_fazla_token=90 * len(oneriler) + 40)
    return _satirlar(cevap, len(oneriler))


def _anahtar(cumle):
    """Önbellek anahtarı: model + talimat + kaynak cümle. Biri değişirse yeniden yazdırılır."""
    import hashlib
    return hashlib.sha1(f"{ollama.ayarlar.LLM_MODEL}\n{SISTEM}\n{cumle}".encode("utf-8")).hexdigest()[:16]


def _onbellek_oku():
    import json
    try:
        return json.loads(ollama.ayarlar.IPUCU_ONBELLEK.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _onbellek_yaz(veri):
    import json
    try:
        ollama.ayarlar.IPUCU_ONBELLEK.write_text(json.dumps(veri, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass


def md(ipuclari):
    """İpuçlarını markdown maddelerine çevirir."""
    return [f"- {i['metin']}" + (f" [{i['kaynak']}]" if i["kaynak"] else "") for i in ipuclari]


def kaynakca(parcalar):
    return "\n".join(f"[{i}] {p['baslik']} / {p['bolum']}. {p['kaynak']}" for i, p in enumerate(parcalar, 1))


def kaynak_listesi(parcalar):
    return [{"no": i, "baslik": p["baslik"], "bolum": p["bolum"], "kaynak": p["kaynak"]}
            for i, p in enumerate(parcalar, 1)]
