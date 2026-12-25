"""Odak Koçu ayarları. Değiştirmek istediğin her şey burada."""
import os
import sys
from pathlib import Path

_FROZEN = getattr(sys, "frozen", False)
_PAKET_KOK = Path(sys._MEIPASS) if _FROZEN else Path(__file__).resolve().parent.parent
KOC_DIR = _PAKET_KOK / "koc"
if os.environ.get("ODAK_VERI_DIR"):            # deneme / tasinabilir kullanim
    VERI_DIR = Path(os.environ["ODAK_VERI_DIR"])
elif _FROZEN:
    if sys.platform == "darwin":
        VERI_DIR = Path.home() / "Library" / "Application Support" / "OdakBuddy"
    else:
        VERI_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "OdakBuddy"
else:
    VERI_DIR = KOC_DIR
VERI_DIR.mkdir(parents=True, exist_ok=True)

OTURUM_DIR = VERI_DIR / "oturumlar"        # canlı oturum kayıtları (sadece etiket + saat, FOTOĞRAF YOK)
KAYNAK_DIR = KOC_DIR / "kaynaklar"        # RAG için okunacak notlar (.md / .txt)
INDEX_DOSYASI = KOC_DIR / "rag_index.json"  # kaynakların vektörleri (otomatik oluşur)
PLAN_DIR = VERI_DIR / "planlar"            # haftalık planlar

# --- Local AI (Ollama) ---
OLLAMA_URL = os.environ.get("ODAK_OLLAMA_URL", "http://127.0.0.1:11434")   # localhost degil: Windows'ta 2 sn bekletiyor
# 18 Aralık ölçümü (i7-7700HQ): 3b talimata uymuyor (cevabı numaralamıyor, "siz" diyor, anlamı kaydırıyor),
# 7b her seferinde kurala uygun yazıyor. Yazılan ipuçları önbelleğe alındığı için yavaşlık bir kere yaşanır.
LLM_MODEL = "qwen2.5:7b"        # yedek (zayıf bilgisayar): "qwen2.5:3b"
EMBED_MODEL = "bge-m3"          # çok dilli embedding modeli (RAG için)
# Quadro M620 (2 GB) işlemciden YAVAŞ (5 vs 8,4 token/sn) ve iki model sığmadığı için her çağrıda
# modeller birbirini bellekten atıyordu (RAG araması 9,5 sn). False: her şey işlemci + RAM'de (24 GB yeterli).
LLM_GPU = False
IPUCU_ONBELLEK = KOC_DIR / "ipucu_onbellek.json"   # yazılmış ipuçları (aynı öneri bir daha yazdırılmaz)
# İnsan denetimi: yerel model bazen bozuk Türkçe yazıyor, otomatik kontroller hepsini yakalamıyor.
# True: raporda yalnızca kullanıcının IPUCLARI_DUZENLE.txt'ye yazdığı/onayladığı ipuçları çıkar,
# boş bıraktıklarında kaynağın kendi cümlesi. False: yapay zekanın yazdığı doğrudan rapora girer.
IPUCU_ONAY_GEREKLI = True
IPUCU_DUZENLE = KOC_DIR.parent / "IPUCLARI_DUZENLE.txt"   # 14_IPUCLARI_DUZENLE.bat Not Defteri'nde açar
LLM_ZAMAN_ASIMI = 180           # saniye
MODEL_BELLEKTE = "30m"          # modeller son kullanımdan sonra bu kadar bellekte kalır (her seferinde yeniden yüklenmez)

# --- Analiz ---
DAGINIKLIK_MIN_SN = 5           # en az bu kadar süren odak dışı an "dikkat dağılması" sayılır
RAG_SONUC_SAYISI = 3            # rapora kaç kaynak parçası eklensin

SINIF_ADI = {1: "ODAKLI", 2: "DIKKAT_DAGINIK", 3: "DIKKAT_DAGINIK_ASAGI", 4: "KISI_YOK"}
SINIF_TURKCE = {1: "odaklı", 2: "başka yere bakıyor", 3: "aşağı bakıyor / telefon", 4: "masada değil"}
