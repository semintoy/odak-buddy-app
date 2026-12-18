"""Her zaman en ustte kalan, HD puruzsuz (4x supersampling + DPI-aware),
tam yuvarlak, sohbet baloncuklu ve oturum bitisi yonlendirme baloncuklu
yuzen Odak Buddy penceresi.

Ozellikler:
- Windows DPI olceklemesini (SetProcessDpiAwareness) acar -> piksel piksel bulaniklik olmaz.
- Tum yuvarlak yuz, sohbet baloncuğu ve kontrol baloncuklari Pillow ile 4x cozunurlukte
  cizilip LANCZOS ile kucultulur -> puruzsuz ve net goruntu.
- Oturum bitince kamera hemen guvenle kapanir ama Odak Buddy ekranda kalarak
  sohbet baloncugu icinde "Raporu Cikar", "Koca / Plana Git", "Oturumlarim" ve
  "Daha Sonra" baloncuklarini sunar.
"""
import ctypes
import sys
import tkinter as tk
from pathlib import Path

import cv2
from PIL import Image, ImageDraw, ImageFont, ImageTk

# Windows yuksek DPI keskinligi (Tkinter penceresi olusturulmadan ONCE cagrilmali)
if sys.platform.startswith("win"):
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

# Win32 sabitleri
_HWND_TOPMOST = -1
_HWND_NOTOPMOST = -2
_SWP_NOSIZE = 0x0001
_SWP_NOMOVE = 0x0002
_SWP_NOACTIVATE = 0x0010

# Seffaf yapilacak arka plan anahtar rengi
_SEFFAF_HEX = "#010203"
_SEFFAF_RGB = (1, 2, 3)

TEMA = {
    "happy": {
        "kenar": (16, 185, 129, 255),
        "hale": (167, 243, 208, 255),
        "yuz": (52, 211, 153, 255),
        "yuz_ic": (110, 231, 183, 255),
        "yanak": (252, 165, 165, 220),
        "goz": (6, 78, 59, 255),
        "balon_bg": (255, 255, 255, 255),
        "balon_kenar": (16, 185, 129, 255),
        "balon_fg": (6, 95, 70, 255),
        "baslik": "Odaklı",
        "alt": "Harika gidiyorsun!",
    },
    "angry": {
        "kenar": (249, 115, 22, 255),
        "hale": (254, 215, 170, 255),
        "yuz": (251, 146, 60, 255),
        "yuz_ic": (253, 186, 116, 255),
        "yanak": (248, 113, 113, 200),
        "goz": (124, 45, 18, 255),
        "balon_bg": (255, 247, 237, 255),
        "balon_kenar": (249, 115, 22, 255),
        "balon_fg": (154, 52, 18, 255),
        "baslik": "Dikkat dağınık",
        "alt": "Hadi ekrana dönelim!",
    },
    "phone": {
        "kenar": (239, 68, 68, 255),
        "hale": (254, 202, 202, 255),
        "yuz": (248, 113, 113, 255),
        "yuz_ic": (252, 165, 165, 255),
        "yanak": (239, 68, 68, 200),
        "goz": (127, 29, 29, 255),
        "balon_bg": (254, 242, 242, 255),
        "balon_kenar": (239, 68, 68, 255),
        "balon_fg": (153, 27, 27, 255),
        "baslik": "Telefon",
        "alt": "Kenara bırakalım mı?",
    },
    "sleepy": {
        "kenar": (139, 92, 246, 255),
        "hale": (221, 214, 254, 255),
        "yuz": (167, 139, 250, 255),
        "yuz_ic": (196, 181, 253, 255),
        "yanak": (221, 214, 254, 200),
        "goz": (76, 29, 149, 255),
        "balon_bg": (245, 243, 255, 255),
        "balon_kenar": (139, 92, 246, 255),
        "balon_fg": (91, 33, 182, 255),
        "baslik": "Uyukluyor musun?",
        "alt": "Kısa bir mola iyi gelir!",
    },
    "surprised": {
        "kenar": (14, 165, 233, 255),
        "hale": (186, 230, 253, 255),
        "yuz": (56, 189, 248, 255),
        "yuz_ic": (125, 211, 252, 255),
        "yanak": (186, 230, 253, 200),
        "goz": (12, 74, 110, 255),
        "balon_bg": (240, 249, 255, 255),
        "balon_kenar": (14, 165, 233, 255),
        "balon_fg": (7, 89, 133, 255),
        "baslik": "Neredesin?",
        "alt": "Seni bekliyorum!",
    },
    "celebrate": {
        "kenar": (16, 185, 129, 255),
        "hale": (254, 240, 138, 255),
        "yuz": (52, 211, 153, 255),
        "yuz_ic": (110, 231, 183, 255),
        "yanak": (252, 165, 165, 235),
        "goz": (6, 78, 59, 255),
        "balon_bg": (255, 255, 255, 255),
        "balon_kenar": (16, 185, 129, 255),
        "balon_fg": (6, 95, 70, 255),
        "baslik": "Harika iş çıkardın!",
        "alt": "Şimdi ne yapmak istersin?",
    },
}

_FONT_ONBELLEK = {}


def _font(boyut, kalin=False):
    anahtar = (boyut, kalin)
    if anahtar in _FONT_ONBELLEK:
        return _FONT_ONBELLEK[anahtar]
    adaylar = (
        [
            "C:/Windows/Fonts/segoeuib.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
            "/System/Library/Fonts/SFNS.ttf",
            "/System/Library/Fonts/Helvetica.ttc",
        ]
        if kalin else
        [
            "C:/Windows/Fonts/segoeui.ttf",
            "C:/Windows/Fonts/arial.ttf",
            "/System/Library/Fonts/Supplemental/Arial.ttf",
            "/System/Library/Fonts/SFNS.ttf",
            "/System/Library/Fonts/Helvetica.ttc",
        ]
    )
    f = None
    for yol in adaylar:
        if Path(yol).exists():
            try:
                f = ImageFont.truetype(yol, boyut)
                break
            except Exception:
                pass
    if f is None:
        f = ImageFont.load_default()
    _FONT_ONBELLEK[anahtar] = f
    return f


def _sure_bicim(sn):
    sn = max(0, int(sn))
    dk, s = divmod(sn, 60)
    sa, dk = divmod(dk, 60)
    return f"{sa}:{dk:02d}:{s:02d}" if sa else f"{dk:02d}:{s:02d}"


def _sure_kisa(sn):
    sn = max(0, int(sn))
    if sn >= 3600:
        return f"{sn // 3600} sa {(sn % 3600) // 60} dk"
    if sn >= 60:
        return f"{sn // 60} dk"
    return f"{sn} sn"


def _win32_topmost(root, aktif):
    if not sys.platform.startswith("win"):
        return
    try:
        hwnd = ctypes.windll.user32.GetParent(root.winfo_id()) or root.winfo_id()
        flag = _HWND_TOPMOST if aktif else _HWND_NOTOPMOST
        ctypes.windll.user32.SetWindowPos(
            hwnd, flag, 0, 0, 0, 0, _SWP_NOMOVE | _SWP_NOSIZE | _SWP_NOACTIVATE
        )
    except Exception:
        pass


def _rgba_to_colorkey(img_rgba):
    """4x LANCZOS sonrasi yumusak RGBA goruntuyu temiz colorkey RGB'ye donusturur."""
    r, g, b, a = img_rgba.split()
    beyaz_alt = Image.new("RGB", img_rgba.size, (245, 250, 247))
    birlesik = Image.composite(img_rgba.convert("RGB"), beyaz_alt, a)
    mask = a.point(lambda v: 255 if v >= 96 else 0)
    seffaf_zemin = Image.new("RGB", img_rgba.size, _SEFFAF_RGB)
    return Image.composite(birlesik, seffaf_zemin, mask)


def _yuz_ciz_hd(draw, cx, cy, r, tur, goz_kirp, nefes, s):
    """4x cozunurlukte puruzsuz yuvarlak Odak Buddy yuzu cizer."""
    t = TEMA.get(tur, TEMA["happy"])
    n = int(nefes * s)

    # Dis yumusak hale
    draw.ellipse((cx - r - 6 * s - n, cy - r - 6 * s - n,
                  cx + r + 6 * s + n, cy + r + 6 * s + n), fill=t["hale"])
    # Ana yuz dairesi + kalin puruzsuz kenar
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=t["yuz"], outline=t["kenar"], width=max(2, int(3.2 * s)))
    # Ust yumusak parlama
    draw.ellipse((cx - int(r * 0.62), cy - int(r * 0.78),
                  cx + int(r * 0.34), cy - int(r * 0.16)), fill=t["yuz_ic"])

    ex, ey = int(r * 0.36), int(r * 0.14)
    er = max(4, int(r * (0.16 if tur == "surprised" else 0.13)))
    lw = max(2, int(r * 0.085))

    if tur == "sleepy":
        for sx in (-1, 1):
            gx = cx + sx * ex
            draw.arc((gx - int(er * 1.4), cy - ey - er, gx + int(er * 1.4), cy - ey + er),
                     start=15, end=165, fill=t["goz"], width=lw)
    elif goz_kirp:
        for sx in (-1, 1):
            gx = cx + sx * ex
            draw.line((gx - er, cy - ey, gx + er, cy - ey), fill=t["goz"], width=lw)
    else:
        for sx in (-1, 1):
            gx = cx + sx * ex
            draw.ellipse((gx - er, cy - ey - er, gx + er, cy - ey + er), fill=t["goz"])
            pr = max(2, int(er * 0.38))
            draw.ellipse((gx - int(er * 0.45), cy - ey - int(er * 0.50),
                          gx - int(er * 0.45) + pr, cy - ey - int(er * 0.50) + pr),
                         fill=(255, 255, 255, 255))

    if tur in ("happy", "celebrate"):
        yr = max(4, int(r * 0.16))
        for sx in (-1, 1):
            draw.ellipse((cx + sx * int(r * 0.56) - yr, cy + int(r * 0.08) - int(yr * 0.6),
                          cx + sx * int(r * 0.56) + yr, cy + int(r * 0.08) + int(yr * 0.6)),
                         fill=t["yanak"])
        draw.arc((cx - int(r * 0.46), cy - int(r * 0.08),
                  cx + int(r * 0.46), cy + int(r * 0.58)),
                 start=18, end=162, fill=t["goz"], width=lw)
        if tur == "celebrate":
            # Kucuk parlak yildizciklar
            for sx, dy in ((-1, -0.78), (1, -0.72)):
                px, py = cx + sx * int(r * 0.85), cy + int(r * dy)
                sr = int(6 * s)
                draw.polygon([(px, py - sr), (px + sr // 3, py - sr // 3),
                              (px + sr, py), (px + sr // 3, py + sr // 3),
                              (px, py + sr), (px - sr // 3, py + sr // 3),
                              (px - sr, py), (px - sr // 3, py - sr // 3)],
                             fill=(245, 158, 11, 255))
    elif tur in ("angry", "phone"):
        for sx in (-1, 1):
            draw.line((cx + sx * int(r * 0.13), cy - int(r * 0.27),
                       cx + sx * int(r * 0.54), cy - int(r * 0.43)),
                      fill=t["goz"], width=lw)
        draw.arc((cx - int(r * 0.38), cy + int(r * 0.22),
                  cx + int(r * 0.38), cy + int(r * 0.68)),
                 start=200, end=340, fill=t["goz"], width=lw)
    elif tur == "sleepy":
        draw.ellipse((cx - int(r * 0.14), cy + int(r * 0.22),
                      cx + int(r * 0.14), cy + int(r * 0.44)),
                     outline=t["goz"], width=lw)
        draw.text((cx + int(r * 0.52), cy - int(r * 0.72)), "zZ",
                  font=_font(int(12 * s), kalin=True), fill=t["goz"])
    elif tur == "surprised":
        for sx in (-1, 1):
            draw.arc((cx + sx * ex - er, cy - int(r * 0.54),
                      cx + sx * ex + er, cy - int(r * 0.30)),
                     start=200, end=340, fill=t["goz"], width=max(2, int(lw * 0.75)))
        draw.ellipse((cx - int(r * 0.17), cy + int(r * 0.16),
                      cx + int(r * 0.17), cy + int(r * 0.52)),
                     outline=t["goz"], width=lw)


def _ikon_ciz(draw, tur, x, y, r, renk, s):
    """Emoji yerine her ekranda kristal netliginde vektor ikon cizer."""
    lw = max(2, int(1.9 * s))
    if tur == "pin":
        draw.ellipse((x - int(r * 0.36), y - int(r * 0.55), x + int(r * 0.36), y + int(r * 0.12)),
                     fill=renk)
        draw.line((x, y + int(r * 0.08), x, y + int(r * 0.58)), fill=renk, width=lw)
    elif tur == "kamera":
        draw.rounded_rectangle((x - int(r * 0.52), y - int(r * 0.30), x + int(r * 0.52), y + int(r * 0.42)),
                               radius=int(3 * s), outline=renk, width=lw)
        draw.ellipse((x - int(r * 0.20), y - int(r * 0.12), x + int(r * 0.20), y + int(r * 0.28)),
                     outline=renk, width=lw)
        draw.rectangle((x - int(r * 0.22), y - int(r * 0.46), x + int(r * 0.22), y - int(r * 0.30)),
                       fill=renk)
    elif tur == "bitir":
        d = int(r * 0.36)
        draw.line((x - d, y - d, x + d, y + d), fill=renk, width=max(2, int(2.3 * s)))
        draw.line((x + d, y - d, x - d, y + d), fill=renk, width=max(2, int(2.3 * s)))
    elif tur == "boyut":
        d = int(r * 0.42)
        draw.line((x - d, y + d, x + d, y - d), fill=renk, width=lw)
        draw.line((x + d, y - d, x + d - int(4 * s), y - d), fill=renk, width=lw)
        draw.line((x + d, y - d, x + d, y - d + int(4 * s)), fill=renk, width=lw)
        draw.line((x - d, y + d, x - d + int(4 * s), y + d), fill=renk, width=lw)
        draw.line((x - d, y + d, x - d, y + d - int(4 * s)), fill=renk, width=lw)


class YuzenBuddyPenceresi:
    """Kalibrasyon, HD yuvarlak canli buddy ve oturum bitis baloncuk arayuzu."""

    def __init__(self, durum_al, on_bitir, on_kalibre=None, on_ayar=None, on_aksiyon=None,
                 ustte_tut=True, kose="sag_alt", boyut="mini", hedef_dk=0):
        self.durum_al = durum_al
        self.on_bitir = on_bitir
        self.on_kalibre = on_kalibre
        self.on_ayar = on_ayar
        self.on_aksiyon = on_aksiyon
        self.ustte_tut = bool(ustte_tut)
        self.kose = kose
        self.boyut = boyut if boyut in ("mini", "orta") else "mini"
        self.hedef_dk = int(hedef_dk or 0)
        self.kamera_goster = False
        self._mod = None           # "kalibrasyon" | "yuzen" | "bitti"
        self._surukle = None
        self._photo_ref = None
        self._tik = 0
        self._kapandi = False
        self._fare_ustunde = False
        self._hover_btn = None
        self._seffaf_destek = False
        self._buton_bolgeleri = {}     # ad -> ("daire", cx, cy, r) | ("kutu", x1, y1, x2, y2)
        self._son_cizim_imza = None
        self._bitis_bilgi = {}

        self.root = tk.Tk()
        self.root.title("Odak Buddy")
        self.root.configure(bg="#FAFBF8")
        self.root.protocol("WM_DELETE_WINDOW", self._pencere_kapat_istegi)
        self.root.bind("<Escape>", lambda e: self._pencere_kapat_istegi())
        self.root.bind("q", lambda e: self._pencere_kapat_istegi())
        self.root.bind("Q", lambda e: self._pencere_kapat_istegi())
        self.root.bind("p", lambda e: self.kamera_degistir())
        self.root.bind("t", lambda e: self.ustte_degistir())
        self.root.bind("k", lambda e: self._kalibre_tikla())

        self.cerceve = tk.Frame(self.root, bg="#FAFBF8")
        self.cerceve.pack(fill="both", expand=True)

        self._kalibrasyon_kur()
        self._dongu()

    # ---------- Kalibrasyon gorunumu ----------
    def _kalibrasyon_kur(self):
        self._mod = "kalibrasyon"
        self._son_cizim_imza = None
        for w in self.cerceve.winfo_children():
            w.destroy()
        self.root.overrideredirect(False)
        try:
            self.root.attributes("-transparentcolor", "")
        except Exception:
            pass
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", 1.0)
        self.root.configure(bg="#FAFBF8")
        w, h = 680, 540
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self.root.geometry(f"{w}x{h}+{(sw - w) // 2}+{max(20, (sh - h) // 2 - 20)}")
        self.cerceve.configure(bg="#FAFBF8", padx=24, pady=18)

        tk.Label(
            self.cerceve, text="Odaklı Kalibrasyonu",
            font=("Segoe UI", 18, "bold"), bg="#FAFBF8", fg="#065F46"
        ).pack(pady=(0, 4))

        self.kal_alt = tk.Label(
            self.cerceve,
            text="Ekrana ve klavyeye doğal bir şekilde bakarak köşeleri ve kenarları tara.",
            font=("Segoe UI", 10), bg="#FAFBF8", fg="#4B5563", wraplength=600
        )
        self.kal_alt.pack(pady=(0, 12))

        self.kal_cam_lbl = tk.Label(
            self.cerceve, bg="#1F2937", width=460, height=280,
            text="Kamera hazırlanıyor...", fg="#D1D5DB", font=("Segoe UI", 11)
        )
        self.kal_cam_lbl.pack(pady=(0, 12))

        self.kal_bar_canvas = tk.Canvas(
            self.cerceve, width=540, height=16, bg="#E5E7EB", highlightthickness=0
        )
        self.kal_bar_canvas.pack(pady=(2, 6))
        self.kal_bar_fill = self.kal_bar_canvas.create_rectangle(0, 0, 0, 16, fill="#10B981", width=0)

        self.kal_sayac = tk.Label(
            self.cerceve, text="30 sn kaldı · 0 örnek",
            font=("Segoe UI", 11, "bold"), bg="#FAFBF8", fg="#047857"
        )
        self.kal_sayac.pack(pady=(0, 10))

        tk.Button(
            self.cerceve, text="İptal Et (ESC)", command=self._tamamen_kapat,
            font=("Segoe UI", 10, "bold"), bg="#FEE2E2", fg="#991B1B",
            activebackground="#FECACA", relief="flat", padx=16, pady=6, cursor="hand2"
        ).pack()

    # ---------- HD Yuvarlak Yuzen Pencere ----------
    def _yuzen_kur(self, mod="yuzen"):
        self._mod = mod
        self._son_cizim_imza = None
        for w in self.cerceve.winfo_children():
            w.destroy()
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", self.ustte_tut or mod == "bitti")
        try:
            self.root.attributes("-transparentcolor", _SEFFAF_HEX)
            self._seffaf_destek = True
        except Exception:
            self._seffaf_destek = False
        self.root.attributes("-alpha", 1.0 if mod == "bitti" else 0.90)

        bg = _SEFFAF_HEX if self._seffaf_destek else "#F0FDF4"
        self.root.configure(bg=bg)
        self.cerceve.configure(bg=bg, padx=0, pady=0)

        self.canvas = tk.Canvas(self.cerceve, bg=bg, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)

        self.canvas.bind("<ButtonPress-1>", self._canvas_bas)
        self.canvas.bind("<B1-Motion>", self._surukle_git)
        self.canvas.bind("<ButtonRelease-1>", self._surukle_bitir)
        self.canvas.bind("<Double-Button-1>", self._cift_tikla)
        self.canvas.bind("<Enter>", self._fare_girdi)
        self.canvas.bind("<Leave>", self._fare_cikti)
        self.canvas.bind("<Motion>", self._fare_hareket)

        self._yerlesimi_guncelle(konum_sifirla=(mod == "yuzen"))
        _win32_topmost(self.root, self.ustte_tut or mod == "bitti")

    def _olculer(self):
        if self._mod == "bitti":
            return 280, 316, 316, 46, 0, 0
        if self.boyut == "orta":
            w, base_h, r, cam_w, cam_h = 258, 246, 56, 178, 112
        else:
            w, base_h, r, cam_w, cam_h = 210, 200, 44, 152, 96
        h = base_h + (cam_h + 14 if self.kamera_goster else 0)
        return w, h, base_h, r, cam_w, cam_h

    def _yerlesimi_guncelle(self, konum_sifirla=False):
        if self._mod not in ("yuzen", "bitti"):
            return
        w, h, _, _, _, _ = self._olculer()
        self.canvas.configure(width=w, height=h)

        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        pad = 20
        taskbar = 56
        if konum_sifirla:
            konumlar = {
                "sag_alt": (sw - w - pad, sh - h - taskbar),
                "sag_ust": (sw - w - pad, pad),
                "sol_alt": (pad, sh - h - taskbar),
                "sol_ust": (pad, pad),
            }
            x, y = konumlar.get(self.kose, konumlar["sag_alt"])
        else:
            x = min(max(6, self.root.winfo_x()), sw - w - 6)
            y = min(max(6, self.root.winfo_y()), sh - h - 6)
        self.root.geometry(f"{w}x{h}+{x}+{y}")

    # ---------- Fare etkilesimi ----------
    def _buton_bul(self, x, y):
        for ad, sekil in self._buton_bolgeleri.items():
            if sekil[0] == "daire":
                _, bx, by, br = sekil
                if (x - bx) ** 2 + (y - by) ** 2 <= (br + 3) ** 2:
                    return ad
            else:
                _, x1, y1, x2, y2 = sekil
                if x1 <= x <= x2 and y1 <= y <= y2:
                    return ad
        return None

    def _canvas_bas(self, event):
        btn = self._buton_bul(event.x, event.y)
        if btn == "bitir":
            self._oturumu_bitir_istegi()
            return
        if btn == "boyut":
            self.boyut_degistir()
            return
        if btn == "kamera":
            self.kamera_degistir()
            return
        if btn == "pin":
            self.ustte_degistir()
            return
        if btn in ("rapor", "plan", "oturumlar", "sonra"):
            self._bitis_aksiyonu(btn)
            return
        self._surukle = (event.x_root - self.root.winfo_x(), event.y_root - self.root.winfo_y())

    def _surukle_git(self, event):
        if not self._surukle:
            return
        self.root.geometry(f"+{event.x_root - self._surukle[0]}+{event.y_root - self._surukle[1]}")

    def _surukle_bitir(self, _event):
        self._surukle = None

    def _cift_tikla(self, event):
        if self._mod == "yuzen" and not self._buton_bul(event.x, event.y):
            self.boyut_degistir()

    def _fare_girdi(self, _event):
        self._fare_ustunde = True
        if self._mod == "yuzen":
            self.root.attributes("-alpha", 1.0)

    def _fare_cikti(self, _event):
        self._fare_ustunde = False
        if self._hover_btn is not None:
            self._hover_btn = None
            self._son_cizim_imza = None
        if self._mod in ("yuzen", "bitti"):
            self.canvas.configure(cursor="fleur")

    def _fare_hareket(self, event):
        btn = self._buton_bul(event.x, event.y)
        if btn != self._hover_btn:
            self._hover_btn = btn
            self._son_cizim_imza = None
        self.canvas.configure(cursor="hand2" if btn else "fleur")

    # ---------- Kontrol aksiyonlari ----------
    def ustte_degistir(self, deger=None):
        self.ustte_tut = (not self.ustte_tut) if deger is None else bool(deger)
        self.root.attributes("-topmost", self.ustte_tut)
        _win32_topmost(self.root, self.ustte_tut)
        self._son_cizim_imza = None
        if self.on_ayar:
            self.on_ayar(ustte_tut=self.ustte_tut)

    def kamera_degistir(self, deger=None):
        self.kamera_goster = (not self.kamera_goster) if deger is None else bool(deger)
        if self._mod == "yuzen":
            self._yerlesimi_guncelle(konum_sifirla=False)
            self._son_cizim_imza = None
        if self.on_ayar:
            self.on_ayar(kamera_goster=self.kamera_goster)

    def boyut_degistir(self, deger=None):
        self.boyut = ("orta" if self.boyut == "mini" else "mini") if deger is None else deger
        if self._mod == "yuzen":
            self._yerlesimi_guncelle(konum_sifirla=False)
            self._son_cizim_imza = None
        if self.on_ayar:
            self.on_ayar(boyut=self.boyut)

    def kose_degistir(self, kose):
        if kose in ("sag_alt", "sag_ust", "sol_alt", "sol_ust"):
            self.kose = kose
            if self._mod == "yuzen":
                self._yerlesimi_guncelle(konum_sifirla=True)

    def _kalibre_tikla(self):
        if self.on_kalibre:
            self.on_kalibre()

    def _pencere_kapat_istegi(self):
        if self._mod == "yuzen":
            self._oturumu_bitir_istegi()
        else:
            self._tamamen_kapat()

    def _oturumu_bitir_istegi(self):
        # Kamerayi hemen durdur; oturum kaydedildiyse 'bitti' baloncuklari acilacak
        try:
            self.on_bitir()
        except Exception:
            pass

    def _bitis_aksiyonu(self, secim):
        try:
            if self.on_aksiyon:
                self.on_aksiyon(secim, self._bitis_bilgi.get("son_oturum_id"))
        finally:
            self._tamamen_kapat()

    def _tamamen_kapat(self):
        if self._kapandi:
            return
        self._kapandi = True
        try:
            self.on_bitir()
        except Exception:
            pass
        try:
            self.root.destroy()
        except Exception:
            pass

    # ---------- 4x HD Sahne Cizimi (Canli Mod) ----------
    def _canli_sahne_ciz(self, tur, mesaj, gecen_sn, odak_yuzde, kare):
        w, h, base_h, r, cam_w, cam_h = self._olculer()
        goz_kirp = (tur == "happy" and (self._tik % 45) in (0, 1))
        nefes = 2 if (self._tik // 10) % 2 == 0 else 0
        kisa_mesaj = (mesaj or TEMA.get(tur, TEMA["happy"])["alt"]).strip()
        if len(kisa_mesaj) > 25:
            kisa_mesaj = kisa_mesaj[:24] + "…"

        imza = ("yuzen", tur, kisa_mesaj, int(gecen_sn), int(odak_yuzde), goz_kirp, nefes,
                self.boyut, self.ustte_tut, self.kamera_goster, self._hover_btn,
                id(kare) if self.kamera_goster else None)
        if imza == self._son_cizim_imza:
            return
        self._son_cizim_imza = imza

        s = 4  # 4x HD supersampling
        img = Image.new("RGBA", (w * s, h * s), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        t = TEMA.get(tur, TEMA["happy"])
        cx = (w // 2) * s
        cy = (36 + r) * s

        # 1) Ortadaki HD yuvarlak yuz
        _yuz_ciz_hd(draw, cx, cy, r * s, tur, goz_kirp, nefes, s)

        # 2) Ustte sure ve odak % baloncuklari
        sure_txt = _sure_bicim(gecen_sn)
        if self.hedef_dk > 0:
            sure_txt = f"{sure_txt}/{self.hedef_dk}d"
        f_ust = _font(int((10 if self.boyut == "orta" else 9) * s), kalin=True)

        sx1, sy1, sx2, sy2 = (w // 2 - r - 26) * s, 5 * s, (w // 2 + 8) * s, 28 * s
        draw.rounded_rectangle((sx1, sy1, sx2, sy2), radius=12 * s,
                               fill=(255, 255, 255, 255), outline=t["kenar"], width=int(1.6 * s))
        draw.text(((sx1 + sx2) // 2, (sy1 + sy2) // 2), sure_txt, font=f_ust,
                  fill=(31, 41, 55, 255), anchor="mm")

        ox1, oy1, ox2, oy2 = (w // 2 + 14) * s, 5 * s, (w // 2 + r + 26) * s, 28 * s
        draw.rounded_rectangle((ox1, oy1, ox2, oy2), radius=12 * s,
                               fill=t["hale"], outline=t["kenar"], width=int(1.6 * s))
        draw.text(((ox1 + ox2) // 2, (oy1 + oy2) // 2), f"%{int(odak_yuzde)}", font=f_ust,
                  fill=t["balon_fg"], anchor="mm")

        # 3) Yuzun iki yaninda puruzsuz yuvarlak kontrol baloncuklari
        self._buton_bolgeleri.clear()
        br = 15 if self.boyut == "orta" else 13
        sol_x = w // 2 - r - br - 9
        sag_x = w // 2 + r + br + 9
        ust_y = 36 + r - int(r * 0.36)
        alt_y = 36 + r + int(r * 0.38)

        butonlar = [
            ("pin", sol_x, ust_y,
             (16, 185, 129, 255) if self.ustte_tut else (255, 255, 255, 255),
             (255, 255, 255, 255) if self.ustte_tut else (55, 65, 81, 255),
             (5, 150, 105, 255) if self.ustte_tut else (203, 213, 225, 255)),
            ("kamera", sol_x, alt_y,
             (14, 165, 233, 255) if self.kamera_goster else (255, 255, 255, 255),
             (255, 255, 255, 255) if self.kamera_goster else (55, 65, 81, 255),
             (2, 132, 199, 255) if self.kamera_goster else (203, 213, 225, 255)),
            ("bitir", sag_x, ust_y,
             (254, 226, 226, 255), (220, 38, 38, 255), (239, 68, 68, 255)),
            ("boyut", sag_x, alt_y,
             (255, 255, 255, 255), (55, 65, 81, 255), (203, 213, 225, 255)),
        ]
        for ad, bx, by, bg_r, fg_r, kn_r in butonlar:
            buyut = 1.6 if self._hover_btn == ad else 0
            rr = int((br + buyut) * s)
            draw.ellipse((bx * s - rr, by * s - rr, bx * s + rr, by * s + rr),
                         fill=bg_r, outline=kn_r, width=int((2.2 if buyut else 1.6) * s))
            _ikon_ciz(draw, ad, bx * s, by * s, br * s, fg_r, s)
            self._buton_bolgeleri[ad] = ("daire", bx, by, br)

        # 4) Altta sohbet baloncugu (yukari bakan ok + yuvarlak kutu)
        balon_ust = (36 + 2 * r + 15) * s
        balon_alt = (base_h - 6) * s
        balon_pad = 10 * s
        draw.polygon([(cx - 8 * s, balon_ust + 2 * s), (cx, balon_ust - 9 * s), (cx + 8 * s, balon_ust + 2 * s)],
                     fill=t["balon_bg"], outline=t["balon_kenar"], width=int(1.8 * s))
        draw.rounded_rectangle((balon_pad, balon_ust, w * s - balon_pad, balon_alt),
                               radius=18 * s, fill=t["balon_bg"], outline=t["balon_kenar"], width=int(1.8 * s))
        draw.line((cx - 6 * s, balon_ust, cx + 6 * s, balon_ust), fill=t["balon_bg"], width=int(3.2 * s))

        f_bas = _font(int((11 if self.boyut == "orta" else 10) * s), kalin=True)
        f_alt = _font(int((9.5 if self.boyut == "orta" else 8.5) * s), kalin=False)
        draw.text((cx, balon_ust + 15 * s), t["baslik"], font=f_bas, fill=t["balon_fg"], anchor="mm")
        draw.text((cx, balon_ust + 32 * s), kisa_mesaj, font=f_alt, fill=(75, 85, 99, 255), anchor="mm")

        # 4x -> 1x LANCZOS downsample
        kucuk = img.resize((w, h), Image.Resampling.LANCZOS)
        son_rgb = _rgba_to_colorkey(kucuk)

        # 5) Kamera onizlemesi aciksa altina keskin cerceveyle yapistir
        if self.kamera_goster and kare is not None:
            cam_y = base_h + 6
            cam_x = (w - cam_w) // 2
            rgb_cam = cv2.cvtColor(cv2.resize(kare, (cam_w, cam_h), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
            cam_pil = Image.fromarray(rgb_cam)
            # Yuvarlak kose maskesi
            cmask = Image.new("L", (cam_w, cam_h), 0)
            ImageDraw.Draw(cmask).rounded_rectangle((0, 0, cam_w - 1, cam_h - 1), radius=12, fill=255)
            d_son = ImageDraw.Draw(son_rgb)
            d_son.rounded_rectangle((cam_x - 2, cam_y - 2, cam_x + cam_w + 1, cam_y + cam_h + 1),
                                    radius=13, fill=t["kenar"][:3])
            son_rgb.paste(cam_pil, (cam_x, cam_y), cmask)

        self._photo_ref = ImageTk.PhotoImage(son_rgb)
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor="nw", image=self._photo_ref)

    # ---------- 4x HD Sahne Cizimi (Oturum Bitti Yonlendirme Baloncuklari) ----------
    def _bitis_sahne_ciz(self):
        w, h, _, r, _, _ = self._olculer()
        nefes = 2 if (self._tik // 10) % 2 == 0 else 0
        gecen = int(self._bitis_bilgi.get("gecen_sn", 0))
        odak = int(self._bitis_bilgi.get("odak_yuzde", 0))

        imza = ("bitti", nefes, gecen, odak, self._hover_btn)
        if imza == self._son_cizim_imza:
            return
        self._son_cizim_imza = imza

        s = 4
        img = Image.new("RGBA", (w * s, h * s), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        t = TEMA["celebrate"]
        cx = (w // 2) * s
        cy = (14 + r) * s

        # 1) Kutlama yapan yuvarlak Odak Buddy yuzu
        _yuz_ciz_hd(draw, cx, cy, r * s, "celebrate", False, nefes, s)

        # 2) Sohbet baloncugu (oturum ozeti)
        bu = (14 + 2 * r + 15) * s
        ba = bu + 52 * s
        bp = 12 * s
        draw.polygon([(cx - 8 * s, bu + 2 * s), (cx, bu - 9 * s), (cx + 8 * s, bu + 2 * s)],
                     fill=t["balon_bg"], outline=t["balon_kenar"], width=int(2 * s))
        draw.rounded_rectangle((bp, bu, w * s - bp, ba), radius=18 * s,
                               fill=t["balon_bg"], outline=t["balon_kenar"], width=int(2 * s))
        draw.line((cx - 6 * s, bu, cx + 6 * s, bu), fill=t["balon_bg"], width=int(3.4 * s))

        draw.text((cx, bu + 17 * s), "Harika iş çıkardın!",
                  font=_font(12 * s, kalin=True), fill=t["balon_fg"], anchor="mm")
        draw.text((cx, bu + 36 * s), f"{_sure_kisa(gecen)} · %{odak} odak  ·  Ne yapalım?",
                  font=_font(10 * s, kalin=False), fill=(71, 85, 105, 255), anchor="mm")

        # 3) Yonlendirme baloncuklari (2x2 + tam genis ana aksiyon)
        self._buton_bolgeleri.clear()
        y1 = (14 + 2 * r + 15 + 52 + 12)
        balonlar = [
            ("rapor", 16, y1, w - 16, y1 + 38, "✨ Raporlamaya Başla",
             (16, 185, 129, 255), (255, 255, 255, 255), (5, 150, 105, 255)),
            ("plan", 16, y1 + 46, w // 2 - 4, y1 + 82, "Koça / Plana Git",
             (236, 253, 245, 255), (6, 95, 70, 255), (16, 185, 129, 255)),
            ("oturumlar", w // 2 + 4, y1 + 46, w - 16, y1 + 82, "Oturumlarım",
             (224, 242, 254, 255), (7, 89, 133, 255), (14, 165, 233, 255)),
            ("sonra", 56, y1 + 90, w - 56, y1 + 122, "Daha Sonra",
             (255, 255, 255, 255), (71, 85, 105, 255), (203, 213, 225, 255)),
        ]
        for ad, x1, by1, x2, by2, metin, bg_r, fg_r, kn_r in balonlar:
            hover = (self._hover_btn == ad)
            ek = 2 if hover else 0
            draw.rounded_rectangle(((x1 - ek) * s, (by1 - ek) * s, (x2 + ek) * s, (by2 + ek) * s),
                                   radius=18 * s, fill=bg_r, outline=kn_r,
                                   width=int((2.4 if hover else 1.8) * s))
            f_b = _font(int((11 if ad == "rapor" else 9.5) * s), kalin=True)
            draw.text((((x1 + x2) // 2) * s, ((by1 + by2) // 2) * s), metin,
                      font=f_b, fill=fg_r, anchor="mm")
            self._buton_bolgeleri[ad] = ("kutu", x1, by1, x2, by2)

        kucuk = img.resize((w, h), Image.Resampling.LANCZOS)
        son_rgb = _rgba_to_colorkey(kucuk)
        self._photo_ref = ImageTk.PhotoImage(son_rgb)
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor="nw", image=self._photo_ref)

    # ---------- Ana guncelleme dongusu ----------
    def _dongu(self):
        if self._kapandi:
            return
        self._tik += 1
        d = self.durum_al()
        if d.get("kapat"):
            self._tamamen_kapat()
            return

        for k in (d.get("komutlar") or []):
            tur = k.get("komut")
            if tur == "ustte_tut":
                self.ustte_degistir(k.get("deger"))
            elif tur == "kamera":
                self.kamera_degistir(k.get("deger"))
            elif tur == "boyut":
                self.boyut_degistir(k.get("deger"))
            elif tur == "kose":
                self.kose_degistir(k.get("deger"))

        faz = d.get("faz", "kalibrasyon")
        kare = d.get("kare")

        if faz == "kalibrasyon":
            if self._mod != "kalibrasyon":
                self._kalibrasyon_kur()
            yuzde = min(100, max(0, float(d.get("kalibrasyon_yuzde", 0))))
            kalan = max(0, int(round(d.get("kalibrasyon_kalan", 0))))
            ornek = int(d.get("kalibrasyon_ornek", 0))
            if d.get("kamera_uyari"):
                self.kal_alt.configure(text=f"Kamera uyarısı: {d['kamera_uyari']}", fg="#DC2626")
            elif not d.get("yuz_var", True):
                self.kal_alt.configure(text="Yüzün görünmüyor, lütfen kameranın karşısına geç.", fg="#D97706")
            else:
                self.kal_alt.configure(
                    text="Ekrana ve klavyeye doğal bir şekilde bakarak köşeleri ve kenarları tara.",
                    fg="#4B5563"
                )
            self.kal_bar_canvas.coords(self.kal_bar_fill, 0, 0, int(540 * yuzde / 100.0), 16)
            self.kal_sayac.configure(text=f"{kalan} sn kaldı · {ornek} örnek")
            if kare is not None:
                try:
                    rgb = cv2.cvtColor(cv2.resize(kare, (460, 280), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
                    self._photo_ref = ImageTk.PhotoImage(Image.fromarray(rgb))
                    self.kal_cam_lbl.configure(image=self._photo_ref, text="")
                except Exception:
                    pass
        elif faz == "bitti":
            self._bitis_bilgi = {
                "son_oturum_id": d.get("son_oturum_id"),
                "gecen_sn": d.get("gecen_sn", 0),
                "odak_yuzde": d.get("odak_yuzde", 0),
            }
            if self._mod != "bitti":
                self._yuzen_kur(mod="bitti")
            self._bitis_sahne_ciz()
            if self._tik % 25 == 0:
                _win32_topmost(self.root, True)
        else:
            if self._mod != "yuzen":
                self._yuzen_kur(mod="yuzen")

            yuz_tur = d.get("yuz", "happy")
            if d.get("telefon_anlik"):
                yuz_tur = "phone"
            elif d.get("uyukluyor"):
                yuz_tur = "sleepy"

            hedef_alpha = 1.0 if (self._fare_ustunde or yuz_tur != "happy") else 0.90
            try:
                self.root.attributes("-alpha", hedef_alpha)
            except Exception:
                pass

            self._canli_sahne_ciz(
                tur=yuz_tur,
                mesaj=d.get("mesaj"),
                gecen_sn=d.get("gecen_sn", 0),
                odak_yuzde=d.get("odak_yuzde", 100),
                kare=kare,
            )

            if self.ustte_tut and self._tik % 25 == 0:
                _win32_topmost(self.root, True)

        self.root.after(80, self._dongu)

    def calistir(self):
        self.root.mainloop()
