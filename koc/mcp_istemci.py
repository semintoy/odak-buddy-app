"""Uygulamanin MCP istemcisi: Claude Desktop'in kullandigi MCP sunucusunun AYNISINI baslatir ve araclarini cagirir."""
import asyncio
import math
import os
import re
import sys
import threading
from pathlib import Path

from koc import ayarlar, ollama



def sunucu_komutu():
    """MCP sunucusunu baslatan [program, arguman...]. Claude Desktop ayarina da ayni komut yazilir."""
    if getattr(sys, "frozen", False):
        konsol = Path(sys.executable).with_name("OdakBuddyMCP.exe")      # stdin/stdout icin konsollu kopya
        return [str(konsol if konsol.exists() else sys.executable), "--mcp"]
    py = Path(sys.executable).with_name("python.exe")
    return [str(py if py.exists() else sys.executable),
            str(Path(__file__).resolve().parent.parent / "odak_buddy_app.py"), "--mcp"]



class McpHata(RuntimeError):
    """Kullaniciya oldugu gibi gosterilebilecek mesaj."""


_dongu = None
_oturum = None
_araclar = []
_hata = ""
_hazir = threading.Event()
_kilit = threading.Lock()


async def _calis():
    global _oturum, _araclar, _hata
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    komut = sunucu_komutu()
    p = StdioServerParameters(command=komut[0], args=komut[1:],
                              env=dict(os.environ, PYTHONUTF8="1"))
    try:
        with open(os.devnull, "w") as cop:
            async with stdio_client(p, errlog=cop) as (r, w):
                async with ClientSession(r, w) as s:
                    await asyncio.wait_for(s.initialize(), 60)
                    _araclar = [{"ad": t.name, "aciklama": t.description or "",
                                 "sema": getattr(t, "inputSchema", None) or getattr(t, "input_schema", {})}
                                for t in (await s.list_tools()).tools]
                    _oturum = s
                    _hazir.set()
                    await asyncio.Event().wait()
    except Exception as e:
        _hata = f"MCP sunucusu açılamadı: {e}"
    finally:
        _oturum = None
        _hazir.set()


def _isit():      # modeli ve yonergeyi onceden bellege al: ilk soru beklemesin
    try:
        _ornekler(120)
    except Exception:
        pass


def baslat():
    global _dongu, _hata
    with _kilit:
        if _dongu is not None and (_oturum is not None or not _hazir.is_set()):
            return
        _hata = ""
        _hazir.clear()
        _dongu = asyncio.new_event_loop()
        d = _dongu
        threading.Thread(target=lambda: d.run_until_complete(_calis()), daemon=True).start()
        threading.Thread(target=_isit, daemon=True).start()


def durum():
    baslat()
    _hazir.wait(70)
    return {"bagli": _oturum is not None, "hata": _hata, "araclar": _araclar}


def cagir(arac, parametre=None):
    d = durum()
    if not d["bagli"]:
        raise McpHata(d["hata"] or "MCP sunucusuna bağlanılamadı.")
    if arac not in [a["ad"] for a in d["araclar"]]:
        raise McpHata(f"Böyle bir araç yok: {arac}")
    c = asyncio.run_coroutine_threadsafe(_oturum.call_tool(arac, parametre or {}), _dongu).result(60)
    metin = "\n".join(getattr(x, "text", "") for x in c.content)
    if getattr(c, "isError", False) or getattr(c, "is_error", False):
        raise McpHata(metin)
    return {"arac": arac, "parametre": parametre or {}, "sonuc": metin}


# Serbest soru -> MCP araci: soru, yerel embedding modeliyle (bge-m3) bu orneklere anlamca karsilastirilir.
ORNEKLER = {
    "haftalik_ozet": ["Bu haftayı özetle", "Toplam kaç saat çalıştım?", "Telefona kaç kez baktım?",
                      "Dikkatim kaç kez dağıldı?", "Odak oranım yüzde kaç?", "Son iki haftam nasıl geçti?"],
    "saatlere_gore_odak": ["En verimli saatim hangisi?", "Günün hangi saatinde daha odaklıyım?",
                           "Sabah mı akşam mı daha iyi çalışıyorum?", "Odağım hangi saatlerde düşüyor?"],
    "oturum_detayi": ["Son çalışmam nasıldı?", "En son seansımın ayrıntıları", "Bugünkü oturumum nasıl geçti?"],
    "oturumlari_listele": ["Seanslarımı listele", "Hangi günler çalıştım?", "Bütün oturumlarımı göster"],
    "haftalik_plan": ["Bana çalışma planı yap", "Gelecek haftanın programı", "Haftalık planımı göster"],
    "kaynaklarda_ara": ["Telefon dikkati neden dağıtır?", "Nasıl daha iyi odaklanırım?", "Ne sıklıkta mola vermeliyim?",
                        "Pomodoro nedir?", "Derin çalışma ne demek?", "Göz yorgunluğu için ne yapmalıyım?",
                        "Bildirimler neden zararlı?"],
}
EN_AZ_BENZERLIK = 0.55
EN_AZ_KELIME = 0.20
_ornek_vektor = None


def _embed(metinler, zaman_asimi):
    return ollama._istek("/api/embed", {"model": ayarlar.EMBED_MODEL, "input": metinler, "keep_alive": "4h",
                                        "options": ollama._donanim()}, zaman_asimi=zaman_asimi)["embeddings"]


def _ornekler(zaman_asimi):
    global _ornek_vektor
    if _ornek_vektor is None:
        cift = [(a, c) for a, cumleler in ORNEKLER.items() for c in cumleler]
        _ornek_vektor = list(zip([a for a, _ in cift], _embed([c for _, c in cift], zaman_asimi)))
    return _ornek_vektor


def _kos(a, b):
    return sum(x * y for x, y in zip(a, b)) / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))


def _sec(soru, zaman_asimi=20):
    """(arac, benzerlik)"""
    ornek = _ornekler(zaman_asimi)
    v = _embed([soru], zaman_asimi)[0]
    return max(((a, _kos(v, e)) for a, e in ornek), key=lambda x: x[1])


def _sec_yedek(soru):
    """Ollama yoksa: harf parcalarina gore benzerlik (ek model gerekmez)."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    cift = [(a, c) for a, cumleler in ORNEKLER.items() for c in cumleler]
    v = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), sublinear_tf=True)
    m = v.fit_transform([c for _, c in cift])
    skor = (m @ v.transform([soru]).T).toarray().ravel()
    i = int(skor.argmax())
    return cift[i][0], float(skor[i])


def sor(soru):
    """Serbest soru: uygun MCP araci anlam benzerligiyle secilir; sonuc aracin kendi cevabidir (sayi uydurulmaz)."""
    soru = soru.strip()
    if not soru:
        raise McpHata("Bir soru yaz.")
    try:
        arac, benzerlik = _sec(soru)
        secen = f"anlam benzerliği (bge-m3, {benzerlik:.2f})"
    except Exception:             # Ollama yok / kapali
        arac, benzerlik = _sec_yedek(soru)
        secen = f"kelime benzerliği ({benzerlik:.2f}, Ollama kapalı)"
        benzerlik = 1 if benzerlik >= EN_AZ_KELIME else 0
    if benzerlik < EN_AZ_BENZERLIK:
        raise McpHata("Bu soruyu anlayamadım. Çalışman, telefon, verimli saatlerin, planın ya da "
                           "odaklanma hakkında sorabilirsin.")
    gun = 14 if re.search(r"\b(14|iki|2)\s*(gün|hafta)", soru.lower()) else 7
    p = {"soru": soru} if arac == "kaynaklarda_ara" else {} if arac == "oturum_detayi" else {"gun": gun}
    return dict(cagir(arac, p), secen=secen)
