"""Odak Buddy MCP sunucusu: Claude Desktop (veya başka bir MCP istemcisi) oturum kayıtlarını
bu araçlarla okur. Böylece Claude'a "bu hafta en verimli saatim hangisi?" diye sorulabilir.

Claude Desktop bu dosyayı kendisi başlatır (11_CLAUDE_DESKTOP_BAGLA.bat ayarı yapar).
Elle denemek için:  python -m koc.mcp_sunucu   (hiçbir şey yazmaz, bekler; Ctrl+C ile çık)"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))   # Claude Desktop başka klasörden başlatır

from koc import analiz, ayarlar, plan, rag  # noqa: E402

try:                                   # mcp 2.x
    from mcp.server.mcpserver import MCPServer as _Sunucu
except ImportError:                    # mcp 1.x
    from mcp.server.fastmcp import FastMCP as _Sunucu

sunucu = _Sunucu("odak-buddy")


@sunucu.tool()
def oturumlari_listele(gun: int = 7) -> str:
    """Son N gündeki Odak Buddy çalışma oturumlarını listeler (tarih, süre, odak yüzdesi)."""
    dosyalar = analiz.oturumlari_bul(gun)
    if not dosyalar:
        return f"Son {gun} günde oturum yok."
    satirlar = []
    for yol in dosyalar:
        o = analiz.ozet(yol)
        if o.get("toplam_sn"):
            satirlar.append(f"{o['oturum']}: {o['baslangic']}-{o['bitis']}, {analiz.dk(o['toplam_sn'])}, "
                            f"odak %{o['odak_yuzde_masadayken']}, telefon {o['telefon_sayisi']} kez"
                            + (" (örnek veri)" if o["ornek_veri"] else ""))
    return "\n".join(satirlar)


@sunucu.tool()
def oturum_detayi(oturum: str = "") -> str:
    """Bir oturumun ayrıntılı özeti. oturum boş bırakılırsa en son oturum.
    oturum adı oturumlari_listele çıktısındaki addır (ör. oturum_20261211_140501)."""
    if oturum:
        yol = ayarlar.OTURUM_DIR / (Path(oturum).stem + ".csv")
        if not yol.exists():
            return f"Böyle bir oturum yok: {oturum}"
    else:
        dosyalar = analiz.oturumlari_bul()
        if not dosyalar:
            return "Hiç oturum yok."
        yol = dosyalar[0]
    return analiz.ozet_metni(analiz.ozet(yol))


@sunucu.tool()
def haftalik_ozet(gun: int = 7) -> str:
    """Son N günün toplamı: toplam çalışma, odak yüzdesi, telefon ve dikkat dağılması sayıları."""
    toplam = {"sure": 0, "masada": 0, "odak": 0, "telefon": 0, "daginik": 0, "oturum": 0}
    for yol in analiz.kullanilacak_oturumlar(gun):          # gerçek oturum varsa örnek veri karışmaz
        o = analiz.ozet(yol)
        if not o.get("toplam_sn"):
            continue
        toplam["oturum"] += 1
        toplam["sure"] += o["toplam_sn"]
        toplam["masada"] += o["masada_sn"]
        toplam["odak"] += o["sure_sn"][1]
        toplam["telefon"] += o["telefon_sayisi"]
        toplam["daginik"] += o["dikkat_dagilma_sayisi"]
    if not toplam["oturum"]:
        return f"Son {gun} günde oturum yok."
    yuzde = round(100 * toplam["odak"] / toplam["masada"]) if toplam["masada"] else 0
    return (f"Son {gun} gün: {toplam['oturum']} oturum, toplam {analiz.dk(toplam['sure'])}, "
            f"odaklı {analiz.dk(toplam['odak'])} (masadayken %{yuzde}), "
            f"telefon {toplam['telefon']} kez, dikkat dağılması {toplam['daginik']} kez.")


@sunucu.tool()
def saatlere_gore_odak(gun: int = 7) -> str:
    """Son N günde günün hangi saatinde ne kadar odaklı olunduğu (en verimli saati bulmak için)."""
    saat = analiz.saatlik_odak(gun, analiz.kullanilacak_oturumlar(gun))
    if not saat:
        return "Yeterli veri yok (her saat için en az 1 dakika gerekir)."
    return "\n".join(f"{h}: odak %{v['odak_yuzde']} ({v['dakika']} dk veri)" for h, v in saat.items())


@sunucu.tool()
def haftalik_plan(gun: int = 7) -> str:
    """Gelecek hafta için çalışma planının dayanağı: son N günün sayıları ve bunlardan Python'un çıkardığı
    plan iskeleti (blok süresi, mola, en verimli saatler). Varsa en son kaydedilen haftalık planı da ekler.
    Kullanıcıya plan önerirken bu sayıların dışına çıkma."""
    s = plan.haftanin_sayilari(gun)
    if s is None:
        return f"Son {gun} günde oturum yok."
    metin = (f"HAFTANIN SAYILARI\n{plan.sayilar_metni(s)}\n\n"
             f"PLAN İSKELETİ\n{plan.iskelet_metni(plan.iskelet(s))}")
    son = plan.son_plan()
    if son:
        metin += f"\n\nEN SON KAYDEDİLEN PLAN ({son.name})\n{son.read_text(encoding='utf-8')}"
    return metin


@sunucu.tool()
def kaynaklarda_ara(soru: str, adet: int = 3) -> str:
    """Odak, dikkat, Pomodoro, mola ve telefon kullanımı üzerine yüklenen kaynak notlarda arama yapar (RAG).
    Öneri verirken SADECE bu kaynakları kullan ve kaynağı [1], [2] diye belirt. Benzerlik skoru düşükse
    (0,45 altı) kaynaklarda bu konu yok demektir: bunu kullanıcıya söyle, uydurma."""
    sonuc = rag.ara(soru, k=max(1, min(adet, 6)))
    if not sonuc:
        return "Kaynak bulunamadı."
    return "\n\n".join(f"[{i}] {p['baslik']} / {p['bolum']} (kaynak: {p['kaynak']}; benzerlik {p['skor']:.2f}, "
                       f"{p['yontem']})\n{p['metin']}" for i, p in enumerate(sonuc, 1))


@sunucu.tool()
def son_rapor(oturum: str = "") -> str:
    """Odak Koçu'nun bir oturum için hazırladığı rapor (sayılar, değerlendirme, kaynaklı ipuçları).
    oturum boşsa raporu olan en son oturum. Rapor yoksa önce oturum_detayi kullan."""
    from koc import rapor
    dosyalar = ([ayarlar.OTURUM_DIR / (Path(oturum).stem + ".csv")] if oturum else analiz.oturumlari_bul())
    for yol in dosyalar:
        md = rapor.rapor_yolu(yol, ".md")
        if md.exists():
            return md.read_text(encoding="utf-8")
    return "Bu oturum için hazırlanmış rapor yok." if oturum else "Hiç rapor yok."


def calistir():
    """OdakBuddyMCP.exe --mcp"""
    import threading

    import sklearn.feature_extraction.text  # noqa: F401  sunucu calisirken yuklenince Windows'ta takiliyor
    from koc import ollama
    ayarlar.LLM_ZAMAN_ASIMI = 20             # Ollama bu surede cevap vermezse RAG yedek aramaya gecer

    def isit():
        try:
            ollama.embed(["ısınma"])
        except Exception:
            pass
    threading.Thread(target=isit, daemon=True).start()
    sunucu.run()


if __name__ == "__main__":
    calistir()
