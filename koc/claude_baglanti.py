"""Claude Desktop'a Odak Buddy MCP sunucusunu ekler. Diger ayarlar korunur, once yedek alinir."""
import json
import os
import shutil
import sys
from pathlib import Path

from koc import mcp_istemci

AD = "odak-buddy-app"


def _ayar_dosyalari():
    if sys.platform == "darwin":
        return [Path.home() / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"]
    yollar = [Path(os.environ["APPDATA"]) / "Claude" / "claude_desktop_config.json"]
    yerel = Path(os.environ.get("LOCALAPPDATA", ""))           # Microsoft Store kurulumu ayari burada tutar
    yollar += [p / "claude_desktop_config.json" for p in yerel.glob("Packages/Claude_*/LocalCache/Roaming/Claude")]
    return yollar


def bagla():
    dosyalar = [y for y in _ayar_dosyalari() if y.parent.exists()]
    if not dosyalar:
        raise mcp_istemci.McpHata("Claude Desktop bulunamadı. Önce claude.ai/download adresinden kur, bir kez aç.")
    komut = mcp_istemci.sunucu_komutu()
    okunan = []
    for yol in dosyalar:                       # once hepsini oku: biri bozuksa hicbirine yazma
        metin = yol.read_text(encoding="utf-8-sig") if yol.exists() else ""
        try:
            ayar = json.loads(metin) if metin.strip() else {}
            ayar.setdefault("mcpServers", {})[AD] = {"command": komut[0], "args": komut[1:]}
        except (ValueError, AttributeError, TypeError) as e:
            raise mcp_istemci.McpHata(f"Claude ayar dosyası okunamadı, değiştirilmedi: {yol}") from e
        okunan.append((yol, ayar))
    for yol, ayar in okunan:
        if yol.exists():
            shutil.copy(yol, yol.with_name(yol.name + ".odakbuddy_yedek"))
        yol.write_text(json.dumps(ayar, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"ok": True, "ad": AD}
