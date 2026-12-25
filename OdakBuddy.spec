# -*- mode: python ; coding: utf-8 -*-
# python -m PyInstaller --noconfirm OdakBuddy.spec
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules, copy_metadata

datas = [('models', 'models'), ('Modeller', 'Modeller'), ('koc/panel', 'koc/panel'), ('koc/kaynaklar', 'koc/kaynaklar'),
         ('koc/rag_index.json', 'koc'), ('koc/ipucu_onbellek.json', 'koc'), ('IPUCLARI_DUZENLE.txt', '.')]
datas += collect_data_files('mediapipe') + copy_metadata('mcp')
a = Analysis(
    ['odak_buddy_app.py'],
    pathex=[],
    binaries=collect_dynamic_libs('mediapipe'),
    datas=datas,
    hiddenimports=['sklearn.ensemble._forest', 'sklearn.tree._tree', 'sklearn.utils._typedefs', 'PIL._tkinter_finder',
                   *collect_submodules('mcp.server'), *collect_submodules('mcp.client')],
    excludes=['torch', 'torchvision', 'torchaudio', 'ultralytics', 'onnxruntime', 'pytest', 'IPython', 'jupyter',
              'rfc3987_syntax', 'lark'],      # jsonschema'nin istege bagli parcasi; veri dosyasi eksik kalinca MCP acilmiyor,
    noarchive=False,
)
pyz = PYZ(a.pure)


def program(ad, konsol):
    return EXE(pyz, a.scripts, [], exclude_binaries=True, name=ad, upx=False, console=konsol, icon=['odak_buddy.ico'])


programlar = [program('OdakBuddy', False)]            # pencereli: siyah pencere acilmaz
if sys.platform == 'win32':
    programlar.append(program('OdakBuddyMCP', True))  # MCP sunucusu: Windows'ta stdin/stdout icin konsollu olmali
coll = COLLECT(*programlar, a.binaries, a.datas, upx=False, name='OdakBuddy')
if sys.platform == 'darwin':
    # kamera izni metni burada verilir: sonradan Info.plist degistirmek imzayi bozuyordu
    app = BUNDLE(coll, name='OdakBuddy.app', icon='odak_buddy.ico', bundle_identifier='com.semintoy.odakbuddy',
                 version='1.1', info_plist={
                     'CFBundleExecutable': 'OdakBuddy',
                     'NSCameraUsageDescription': 'Odak Buddy odak takibi icin kamerayi sadece yerel olarak kullanir.'})
