"""Odak Buddy Web Arayuzu & Odak Kocu paneli:
- Canli Odak Buddy oturumu baslatma / bitirme (her zaman ustte yuzen yuz penceresi ile)
- Oturumlar ve tek tikla AI/RAG koc raporu
- Haftalik calisma plani

Sadece bu bilgisayardan erisilir (127.0.0.1); internete hicbir veri gitmez. Ek kutuphane gerekmez.
Kullanim:  python -m koc.panel             (13_ODAK_PANELI.bat / 15_ODAK_BUDDY_WEB.bat)
           python -m koc.panel --oturum oturum_20261211_140501   (o oturumu acar, raporu baslatir)"""
from datetime import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from koc import analiz, ayarlar, claude_baglanti, mcp_istemci, ollama, ornek_oturum, plan, rapor

SAYFA = ayarlar.KOC_DIR / "panel" / "index.html"
PORTLAR = range(8765, 8776)
_llm_kilidi = threading.Lock()          # ayni anda tek uretim (kucuk bilgisayari zorlamasin)
_canli_kilidi = threading.Lock()
_canli_proc = None
_son_istek = 0.0                        # sayfa 15 sn'de bir durum sorar; pencere acik mi anlamak icin
_ID = re.compile(r"^[A-Za-z0-9_]+$")

DURUM_DOSYASI = ayarlar.VERI_DIR / "canli_durum.json"
KOMUT_DOSYASI = ayarlar.VERI_DIR / "canli_komut.json"
DUR_BAYRAGI = ayarlar.VERI_DIR / "canli_dur.flag"


def _oturum_yolu(oturum_id):
    if not oturum_id or not _ID.match(oturum_id):
        return None
    yol = ayarlar.OTURUM_DIR / f"{oturum_id}.csv"
    return yol if yol.exists() else None


def _json_oku(yol):
    try:
        return json.loads(Path(yol).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _canli_calisiyor_mu():
    global _canli_proc
    return _canli_proc is not None and _canli_proc.poll() is None


def canli_durum():
    with _canli_kilidi:
        calisiyor = _canli_calisiyor_mu()
        veri = _json_oku(DURUM_DOSYASI) or {}
        if not calisiyor:
            veri["aktif"] = False
            if veri.get("faz") not in (None, "bosta", "bitti"):
                veri["faz"] = "bosta"
        else:
            if veri.get("faz") == "bitti":
                veri["aktif"] = False
            else:
                veri.setdefault("aktif", True)
                veri.setdefault("faz", "baslatiliyor")
        veri.setdefault("faz", "bosta")
        veri.setdefault("aktif", False)
        return veri


def canli_baslat(secenek=None):
    global _canli_proc
    secenek = secenek or {}
    with _canli_kilidi:
        if _canli_calisiyor_mu():
            return canli_durum()

        DUR_BAYRAGI.unlink(missing_ok=True)
        KOMUT_DOSYASI.unlink(missing_ok=True)

        ustte = 1 if secenek.get("ustte_tut", True) else 0
        kose = secenek.get("kose", "sag_alt")
        if kose not in ("sag_alt", "sag_ust", "sol_alt", "sol_ust"):
            kose = "sag_alt"
        boyut = secenek.get("boyut", "mini")
        if boyut not in ("mini", "orta"):
            boyut = "mini"
        hedef = max(0, min(240, int(secenek.get("hedef_dk") or 0)))
        karar = secenek.get("karar") or "C2sn"
        if karar not in ("A", "B", "BK", "C", "CK", "D", "C2sn"):
            karar = "C2sn"

        baslangic = {
            "aktif": True,
            "faz": "baslatiliyor",
            "kalibrasyon_yuzde": 0.0,
            "kalibrasyon_kalan": 30,
            "kalibrasyon_ornek": 0,
            "yuz": "happy",
            "mesaj": "Odak Buddy başlatılıyor...",
            "gecen_sn": 0,
            "odak_sn": 0,
            "odak_yuzde": 100,
            "seri_sn": 0,
            "en_uzun_seri_sn": 0,
            "telefon": 0,
            "daginik": 0,
            "hedef_dk": hedef,
            "ustte_tut": bool(ustte),
            "kamera_goster": False,
            "boyut": boyut,
            "kose": kose,
            "oturum_id": None,
            "son_oturum_id": None,
            "hata": "",
            "son_bloklar": [],
        }
        try:
            DURUM_DOSYASI.write_text(json.dumps(baslangic, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass

        base_cmd = [sys.executable, "--canli"] if getattr(sys, "frozen", False) else [sys.executable, "-m", "koc.canli_oturum"]
        cmd = base_cmd + [
            "--ustte", str(ustte),
            "--kose", kose,
            "--boyut", boyut,
            "--hedef", str(hedef),
            "--karar", karar,
        ]
        env = os.environ.copy()
        env["PYTHONUTF8"] = "1"
        kw = {"cwd": str(ayarlar.VERI_DIR), "env": env}
        if sys.platform == "win32" and getattr(sys, "frozen", False):
            kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        _canli_proc = subprocess.Popen(cmd, **kw)
        return baslangic


def canli_bitir():
    with _canli_kilidi:
        if _canli_calisiyor_mu():
            try:
                DUR_BAYRAGI.write_text("stop", encoding="utf-8")
            except OSError:
                pass
            return {"ok": True, "mesaj": "Oturum güvenli şekilde sonlandırılıyor..."}
        return {"ok": True, "mesaj": "Aktif oturum yok."}


def _canliyi_kapat():
    """Uygulama kapanirken: seansi guvenle bitir (kayit yazilsin, kamera birakilsin), sonra yuzen pencereyi kapat."""
    if not _canli_calisiyor_mu():
        return
    canli_bitir()
    for _ in range(40):
        if not _canli_calisiyor_mu():
            return
        if (_json_oku(DURUM_DOSYASI) or {}).get("faz") in ("bitti", "bosta"):   # kayit ve kamera kapandiktan SONRA yazilir
            time.sleep(0.5)
            _canli_proc.terminate()
            return
        time.sleep(0.25)


def canli_komut(veri):
    if not isinstance(veri, dict) or not veri.get("komut"):
        return {"ok": False, "hata": "Geçersiz komut."}
    with _canli_kilidi:
        if not _canli_calisiyor_mu():
            return {"ok": False, "hata": "Aktif oturum yok."}
        mevcut = _json_oku(KOMUT_DOSYASI)
        liste = mevcut if isinstance(mevcut, list) else ([mevcut] if isinstance(mevcut, dict) else [])
        liste.append({"komut": veri.get("komut"), "deger": veri.get("deger")})
        try:
            KOMUT_DOSYASI.write_text(json.dumps(liste, ensure_ascii=False), encoding="utf-8")
        except OSError as exc:
            return {"ok": False, "hata": str(exc)}
        return {"ok": True}


def durum():
    modeller = ollama.calisiyor_mu()
    dosyalar = analiz.oturumlari_bul() if ayarlar.OTURUM_DIR.exists() else []
    gercek = [p for p in dosyalar if not p.name.startswith("ornek_")]
    eksik = [m for m in (ayarlar.LLM_MODEL, ayarlar.EMBED_MODEL)
             if modeller is not None and not any(x.split(":")[0] == m.split(":")[0] and
                                                  (":" not in m or x == m) for x in modeller)]

    # Bugunun ozeti (gercek oturumlar)
    bugun = datetime.now().date()
    bugun_sn = 0
    bugun_masada = 0
    bugun_odak = 0
    bugun_oturum = 0
    for p in gercek:
        try:
            if analiz.baslangic_zamani(p).date() != bugun:
                continue
            o = analiz.ozet(p)
            if o.get("toplam_sn"):
                bugun_oturum += 1
                bugun_sn += o["toplam_sn"]
                bugun_masada += o["masada_sn"]
                bugun_odak += o["sure_sn"][1]
        except Exception:
            continue

    return {
        "ollama": modeller is not None,
        "eksik_model": eksik,
        "llm_model": ayarlar.LLM_MODEL,
        "oturum": len(dosyalar),
        "gercek_oturum": len(gercek),
        "ornek_oturum": len(dosyalar) - len(gercek),
        "canli_aktif": _canli_calisiyor_mu(),
        "bugun": {
            "oturum": bugun_oturum,
            "toplam_sn": bugun_sn,
            "odak_sn": bugun_odak,
            "odak_yuzde": round(100 * bugun_odak / bugun_masada) if bugun_masada else 0,
        },
    }


def oturumlar():
    liste = []
    for yol in (analiz.oturumlari_bul() if ayarlar.OTURUM_DIR.exists() else []):
        o = analiz.ozet(yol)
        if not o.get("toplam_sn"):
            continue
        liste.append({
            "id": yol.stem, "ornek": o["ornek_veri"], "baslangic": o["baslangic"], "bitis": o["bitis"],
            "tarih_iso": analiz.baslangic_zamani(yol).isoformat(),
            "toplam_sn": o["toplam_sn"], "odak_yuzde": o["odak_yuzde_masadayken"],
            "telefon": o["telefon_sayisi"], "daginik": o["dikkat_dagilma_sayisi"],
            "rapor_var": rapor.rapor_yolu(yol).exists(),
        })
    return liste


def oturum(oturum_id):
    yol = _oturum_yolu(oturum_id)
    if yol is None:
        return None
    o = analiz.ozet(yol)
    iyi, gel = rapor.degerlendirme(o) if o.get("toplam_sn") else ("", "")
    return {"id": oturum_id, "ozet": o, "zaman_cizgisi": analiz.zaman_cizgisi(yol),
            "iyi_giden": iyi, "gelistirilecek": gel,
            "rapor": _json_oku(rapor.rapor_yolu(yol))}


def hafta():
    s = plan.haftanin_sayilari()
    son = plan.son_plan(".json")
    return {"sayilar": s, "iskelet": plan.iskelet(s) if s else None, "plan": _json_oku(son) if son else None}


class Isleyici(BaseHTTPRequestHandler):
    server_version = "OdakBuddy/2.0"

    def log_message(self, *a):          # siyah pencereyi istek satirlariyla doldurma
        pass

    def _gonder(self, kod, veri, tur="application/json; charset=utf-8"):
        govde = veri if isinstance(veri, bytes) else json.dumps(veri, ensure_ascii=False).encode("utf-8")
        self.send_response(kod)
        self.send_header("Content-Type", tur)
        self.send_header("Content-Length", str(len(govde)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(govde)

    def _hata(self, kod, mesaj):
        self._gonder(kod, {"hata": mesaj})

    def _govde_json(self):
        uzunluk = int(self.headers.get("Content-Length") or 0)
        if uzunluk <= 0 or uzunluk > 65536:
            return {}
        ham = self.rfile.read(uzunluk)
        try:
            return json.loads(ham.decode("utf-8"))
        except ValueError:
            return {}

    def do_GET(self):
        global _son_istek
        _son_istek = time.time()
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path in ("/", "/index.html"):
                return self._gonder(200, SAYFA.read_bytes(), "text/html; charset=utf-8")
            if u.path == "/api/durum":
                return self._gonder(200, durum())
            if u.path == "/api/canli/durum":
                return self._gonder(200, canli_durum())
            if u.path == "/api/oturumlar":
                return self._gonder(200, oturumlar())
            if u.path == "/api/oturum":
                v = oturum(q.get("id"))
                return self._gonder(200, v) if v else self._hata(404, "Oturum bulunamadı.")
            if u.path == "/api/kimlik":
                return self._gonder(200, {"veri": str(ayarlar.VERI_DIR)})
            if u.path == "/api/mcp":
                return self._gonder(200, mcp_istemci.durum())
            if u.path == "/api/hafta":
                return self._gonder(200, hafta())
            return self._hata(404, "Sayfa yok.")
        except Exception as e:          # panel cokmesin, hatayi sayfada goster
            return self._hata(500, f"Beklenmeyen hata: {e}")

    def do_POST(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if self.headers.get("X-Odak-Panel") != "1":      # baska sitelerin bu adrese istek atmasini engeller
            return self._hata(403, "İzin yok.")
        try:
            if u.path == "/api/canli/baslat":
                return self._gonder(200, canli_baslat(self._govde_json()))
            if u.path == "/api/canli/bitir":
                return self._gonder(200, canli_bitir())
            if u.path == "/api/canli/komut":
                v = canli_komut(self._govde_json())
                return self._gonder(200 if v.get("ok") else 400, v)
            if u.path == "/api/mcp/cagir":
                g = self._govde_json()
                return self._gonder(200, mcp_istemci.cagir(g.get("arac"), g.get("parametre")))
            if u.path == "/api/mcp/sor":
                with _llm_kilidi:
                    return self._gonder(200, mcp_istemci.sor(str(self._govde_json().get("soru", ""))[:300]))
            if u.path == "/api/claude_bagla":
                return self._gonder(200, claude_baglanti.bagla())
            if u.path == "/api/claude_ac":
                webbrowser.open("claude://") if sys.platform == "darwin" else os.startfile("claude://")
                return self._gonder(200, {"ok": True})
            if u.path == "/api/rapor":
                yol = _oturum_yolu(q.get("id"))
                if yol is None:
                    return self._hata(404, "Oturum bulunamadı.")
                with _llm_kilidi:
                    v = rapor.olustur(yol, yazdir=False)
                return self._gonder(200, v) if v else self._hata(400, "Bu oturumda kayıt yok.")
            if u.path == "/api/dosya_ac":
                # Raporun .md dosyasini (ya da son haftalik plani) Windows'un varsayilan programiyla acar.
                if q.get("tur") == "plan":
                    hedef = plan.son_plan(".md")
                else:
                    yol = _oturum_yolu(q.get("id"))
                    hedef = rapor.rapor_yolu(yol, ".md") if yol else None
                if not hedef or not Path(hedef).exists():
                    return self._hata(404, "Rapor dosyası henüz yok.")
                try:
                    os.startfile(str(hedef))
                except (AttributeError, OSError):
                    subprocess.Popen(["explorer", "/select,", str(hedef)])
                return self._gonder(200, {"ok": True, "yol": str(hedef)})
            if u.path == "/api/plan":
                with _llm_kilidi:
                    v = plan.olustur(yazdir=False)
                return self._gonder(200, v) if v else self._hata(400, "Son 7 günde oturum yok.")
            if u.path == "/api/ornek":
                if q.get("islem") == "sil":
                    ornek_oturum.sil()
                else:
                    ornek_oturum.uret()
                return self._gonder(200, durum())
            return self._hata(404, "Sayfa yok.")
        except mcp_istemci.McpHata as e:      # kullaniciya yazilmis anlasilir mesaj
            return self._hata(400, str(e))
        except Exception as e:
            return self._hata(500, f"Beklenmeyen hata: {e}")


def _tarayici_bul():
    """Adres cubuksuz uygulama penceresi (--app) icin Edge veya Chrome bulur."""
    adaylar = []
    if sys.platform == "win32":
        pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        la = os.environ.get("LOCALAPPDATA", "")
        adaylar = [
            Path(pf86) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            Path(pf) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            Path(pf) / "Google" / "Chrome" / "Application" / "chrome.exe",
            Path(pf86) / "Google" / "Chrome" / "Application" / "chrome.exe",
            Path(la) / "Google" / "Chrome" / "Application" / "chrome.exe",
        ]
        for ad in ("msedge", "chrome"):
            p = shutil.which(ad)
            if p:
                adaylar.append(Path(p))
    elif sys.platform == "darwin":
        adaylar = [
            Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
            Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
            Path("/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"),
        ]
    for yol in adaylar:
        if yol.exists():
            return str(yol)
    return None


def _uygulama_penceresi_ac(adres):
    """Odak Buddy'yi adres cubuksuz, sekmesiz tam masaustu uygulama penceresinde acar."""
    exe = _tarayici_bul()
    if not exe:
        webbrowser.open(adres)
        return None
    profil = Path(os.environ.get("LOCALAPPDATA", str(ayarlar.VERI_DIR))) / "OdakBuddy" / "app_pencere"
    profil.mkdir(parents=True, exist_ok=True)
    cmd = [
        exe,
        f"--app={adres}",
        f"--user-data-dir={profil}",
        "--window-size=1160,740",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-extensions",
    ]
    # Cift tiklayinca Windows bu degiskeni ekliyor; Edge onu gorunce kendini yeniden baslatip
    # ilk islemi kapatiyor, biz de pencere kapandi sanip uygulamayi kapatiyorduk.
    ortam = {k: v for k, v in os.environ.items() if k.upper() != "__COMPAT_LAYER"}
    try:
        return subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=ortam)
    except OSError:
        webbrowser.open(adres)
        return None


class _Sunucu(ThreadingHTTPServer):
    # Windows'ta True olursa iki kopya AYNI porta baglanir ve istekler karisir
    allow_reuse_address = sys.platform != "win32"


def _acik_kopya():
    """Ayni kayitlarla calisan bir Odak Buddy zaten aciksa adresi."""
    try:
        port = int((ayarlar.VERI_DIR / "panel_port.txt").read_text(encoding="utf-8"))
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/kimlik", timeout=2) as r:
            if json.loads(r.read()).get("veri") == str(ayarlar.VERI_DIR):
                return f"http://127.0.0.1:{port}/"
    except Exception:
        pass
    return None


def ac(oturum_id=None, tarayici=True):
    acik = _acik_kopya()
    if acik:                       # ikinci kez tiklandi: yeni sunucu acma, acik olani goster
        if tarayici:
            _uygulama_penceresi_ac(acik)
        return
    for port in PORTLAR:
        try:
            sunucu = _Sunucu(("127.0.0.1", port), Isleyici)
            break
        except OSError:
            continue
    else:
        sys.exit("Panel açılamadı: 8765-8775 portları dolu. Açık bir Odak Buddy penceresi var mı?")
    try:
        (ayarlar.VERI_DIR / "panel_port.txt").write_text(str(port), encoding="utf-8")
    except OSError:
        pass
    mcp_istemci.baslat()
    adres = f"http://127.0.0.1:{port}/"
    if oturum_id:
        adres += f"#oturum={oturum_id}&rapor=1"
    if not getattr(sys, "frozen", False):
        print("=" * 60)
        print("  ODAK BUDDY açık:", adres)
        print("=" * 60)

    if tarayici:
        t = threading.Thread(target=sunucu.serve_forever, daemon=True)
        t.start()
        proc = _uygulama_penceresi_ac(adres)
        try:
            if proc is not None:
                basla = time.time()
                proc.wait()
                if time.time() - basla < 10:     # tarayici isi baska isleme devretti: sayfa sustugunda kapan
                    while time.time() - max(_son_istek, basla) < 90:
                        time.sleep(1)
            else:
                t.join()
        except KeyboardInterrupt:
            pass
        finally:
            _canliyi_kapat()
            sunucu.shutdown()
            sunucu.server_close()
    else:
        try:
            sunucu.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            _canliyi_kapat()
            sunucu.server_close()


if __name__ == "__main__":
    oid = None
    if "--oturum" in sys.argv:
        i = sys.argv.index("--oturum")
        oid = sys.argv[i + 1] if i + 1 < len(sys.argv) else None
    ac(oid, tarayici="--tarayicisiz" not in sys.argv)
