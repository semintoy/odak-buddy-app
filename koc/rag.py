"""RAG (Retrieval-Augmented Generation): kaynaklar/ klasöründeki notları parçalara böler,
her parçayı vektöre çevirir (embedding) ve soruya en yakın parçaları bulur.
Dil modeli önerisini SADECE bu parçalara dayanarak yazar ve kaynağı [1], [2] diye gösterir.

Ollama'daki embedding modeli yoksa, aynı işi TF-IDF ile (anahtar kelime benzerliği) yapar."""
import hashlib
import json
import math
import re

from koc import ayarlar, ollama


def _parcalar():
    """Her kaynak dosyasını '## ' başlıklarına göre parçalara böler."""
    parcalar = []
    for yol in sorted(ayarlar.KAYNAK_DIR.glob("*.*")):
        if yol.suffix.lower() not in (".md", ".txt"):
            continue
        metin = yol.read_text(encoding="utf-8")
        baslik = metin.splitlines()[0].lstrip("# ").strip() if metin.strip() else yol.stem
        kaynak = re.search(r"^Kaynak:\s*(.+)$", metin, re.M)
        for bolum in re.split(r"\n(?=## )", metin):
            bolum = bolum.strip()
            if not bolum.startswith("## ") or len(bolum) < 40:   # başlık + "Kaynak:" satırı parça değil
                continue
            bolum_adi = bolum.splitlines()[0].lstrip("# ").strip()
            parcalar.append({"dosya": yol.name, "baslik": baslik, "bolum": bolum_adi,
                             "kaynak": kaynak.group(1).strip() if kaynak else yol.name,
                             "metin": bolum})
    return parcalar


def _ozet_hash(parcalar):
    return hashlib.sha1(json.dumps([p["metin"] for p in parcalar], ensure_ascii=False).encode()).hexdigest()


def _kos(a, b):
    ab = sum(x * y for x, y in zip(a, b))
    return ab / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)) + 1e-9)


_KAYIT = None   # indeks bellekte (MCP sunucusu açık kaldıkça dosya her aramada yeniden okunmaz)


def _kayit():
    """Kaynaklar değiştiyse vektörleri yeniden hesaplar, değişmediyse dosyadan okur.
    Kayıtta ayrıca 'sorgular' var: daha önce aranan cümlelerin vektörleri. Rapor ve plan hep aynı birkaç
    cümleyi aradığı için arama anında olur ve embedding modeli dil modelini bellekten atmaz."""
    global _KAYIT
    parcalar = _parcalar()
    h = _ozet_hash(parcalar) + ayarlar.EMBED_MODEL
    if _KAYIT is not None and _KAYIT.get("hash") == h:
        return _KAYIT
    if ayarlar.INDEX_DOSYASI.exists():
        kayit = json.loads(ayarlar.INDEX_DOSYASI.read_text(encoding="utf-8"))
        if kayit.get("hash") == h:
            kayit.setdefault("sorgular", {})
            _KAYIT = kayit
            return kayit
    vektorler = ollama.embed([p["metin"] for p in parcalar])
    for p, v in zip(parcalar, vektorler):
        p["vektor"] = v
    _KAYIT = {"hash": h, "parcalar": parcalar, "sorgular": {}}
    _kaydet()
    return _KAYIT


def _kaydet():
    try:
        ayarlar.INDEX_DOSYASI.write_text(json.dumps(_KAYIT, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass          # salt okunur klasor: kayit yalnizca bellekte kalir


def indeks():
    return _kayit()["parcalar"]


def _sorgu_vektoru(soru):
    kayit = _kayit()
    anahtar = " ".join(soru.lower().split())
    if anahtar not in kayit["sorgular"]:
        kayit["sorgular"][anahtar] = ollama.embed([soru])[0]
        while len(kayit["sorgular"]) > 300:                    # MCP'den gelen serbest sorular şişirmesin
            kayit["sorgular"].pop(next(iter(kayit["sorgular"])))
        _kaydet()
    return kayit["sorgular"][anahtar]


def _tfidf_ara(soru, parcalar, k):
    from sklearn.feature_extraction.text import TfidfVectorizer
    vek = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5)).fit(   # Türkçe ekler için harf parçaları
        [p["metin"] for p in parcalar] + [soru])
    m = vek.transform([p["metin"] for p in parcalar])
    q = vek.transform([soru])
    skor = (m @ q.T).toarray().ravel()
    sira = skor.argsort()[::-1][:k]
    return [dict(parcalar[i], skor=float(skor[i])) for i in sira]


def ara(soru, k=None):
    """Soruya en yakın k kaynak parçası. Dönen her öğe: dosya, baslik, kaynak, metin, skor, yontem."""
    k = k or ayarlar.RAG_SONUC_SAYISI
    try:
        parcalar = indeks()
        q = _sorgu_vektoru(soru)
        sonuc = sorted(parcalar, key=lambda p: _kos(p["vektor"], q), reverse=True)[:k]
        return [dict({x: p[x] for x in ("dosya", "baslik", "bolum", "kaynak", "metin")},
                     skor=round(_kos(p["vektor"], q), 3), yontem="embedding") for p in sonuc]
    except ollama.OllamaYok:
        parcalar = _parcalar()
        if not parcalar:
            return []
        return [dict(p, yontem="tfidf") for p in _tfidf_ara(soru, parcalar, k)]


if __name__ == "__main__":
    import sys
    soru = " ".join(sys.argv[1:]) or "telefona çok bakıyorum ne yapmalıyım"
    for i, p in enumerate(ara(soru), 1):
        print(f"[{i}] {p['baslik']} / {p['bolum']} ({p['yontem']}, skor {p['skor']:.2f})\n{p['metin'][:300]}\n")
