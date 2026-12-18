"""Bilgisayarda çalışan Ollama'ya (local AI) bağlanır. İnternete veri GİTMEZ."""
import json
import urllib.error
import urllib.request

from koc import ayarlar


class OllamaYok(Exception):
    pass


def _istek(yol, veri, zaman_asimi=None):
    req = urllib.request.Request(ayarlar.OLLAMA_URL + yol, data=json.dumps(veri).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=zaman_asimi or ayarlar.LLM_ZAMAN_ASIMI) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        govde = e.read().decode("utf-8", "replace")
        if e.code == 404 and "not found" in govde:
            raise OllamaYok(f"Model indirilmemiş: {veri.get('model')}. "
                            f"Komut: ollama pull {veri.get('model')}") from e
        raise OllamaYok(f"Ollama hata verdi ({e.code}): {govde[:200]}") from e
    except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
        raise OllamaYok("Ollama'ya bağlanılamadı. Ollama uygulaması açık mı? (ollama.com)") from e


def _donanim():
    """Ekran kartı kullanılmasın mı? (ayarlar.LLM_GPU)"""
    return {} if ayarlar.LLM_GPU else {"num_gpu": 0}


def sohbet(sistem, kullanici, sicaklik=0.3, en_fazla_token=None, bicim=None):
    """bicim: JSON semasi (dict) verilirse model cevabi bu yapida JSON olarak verir."""
    secenek = {"temperature": sicaklik, "seed": 7, **_donanim()}   # sabit tohum: aynı soruya aynı cevap
    if en_fazla_token:
        secenek["num_predict"] = en_fazla_token      # cevabi kisa tutar (hem hiz hem tekrar onlemi)
    istek = {
        "model": ayarlar.LLM_MODEL, "stream": False, "keep_alive": ayarlar.MODEL_BELLEKTE,
        "options": secenek,
        "messages": [{"role": "system", "content": sistem}, {"role": "user", "content": kullanici}],
    }
    if bicim:
        istek["format"] = bicim
    cevap = _istek("/api/chat", istek)
    return cevap["message"]["content"].strip()


def embed(metinler):
    cevap = _istek("/api/embed", {"model": ayarlar.EMBED_MODEL, "input": metinler, "options": _donanim(),
                                  "keep_alive": ayarlar.MODEL_BELLEKTE})
    return cevap["embeddings"]


def isit():
    """Dil modelini arka planda belleğe yükler (oturum sürerken), rapor istendiğinde yükleme beklenmez.
    Hata verirse sessizce geçer: Ollama kapalıysa rapor yine çıkar."""
    import threading

    def _yukle():
        try:
            _istek("/api/generate", {"model": ayarlar.LLM_MODEL, "keep_alive": ayarlar.MODEL_BELLEKTE,
                                     "options": _donanim()}, zaman_asimi=120)
        except Exception:
            pass

    threading.Thread(target=_yukle, daemon=True).start()


def calisiyor_mu():
    try:
        with urllib.request.urlopen(ayarlar.OLLAMA_URL + "/api/tags", timeout=3) as r:
            return [m["name"] for m in json.loads(r.read())["models"]]
    except Exception:
        return None
