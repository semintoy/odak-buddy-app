"""Odak Buddy — Tek tikla calisan masaustu uygulamasi giris noktasi.

Normal acilis: Odak Buddy web arayuzunu baslatir ve tarayicida acar.
--mcp argumani: MCP sunucusu (Claude Desktop ve uygulamanin kendisi bunu baslatir).
--canli argumani: Her zaman ustte kalan HD yuvarlak yuzen Buddy + kamera oturumunu baslatir.
"""
import multiprocessing
import sys


def main():
    multiprocessing.freeze_support()
    if "--self-test" in sys.argv:
        import numpy as np
        from focus_detector import FocusDetector
        from model_karar import make_classifier
        from state_classifier import Calibration
        from koc import canli_oturum, yuzen_yuz
        det = FocusDetector()
        f = det.process(np.zeros((480, 640, 3), dtype=np.uint8), 100.0)
        det.close()
        cal = Calibration.from_sweep([(i / 10, 0, 0, 0, 0, 0, 0, 0) for i in range(60)])
        clf = make_classifier(cal, "C2sn")
        clf.update(f, 1.0, None)
        if not hasattr(clf, "model"):
            sys.exit("SELF_TEST_HATA: C2sn modeli acilamadi")
        print("SELF_TEST_OK", clf.ad)
        return

    if "--mcp" in sys.argv:
        from koc import mcp_sunucu
        mcp_sunucu.calistir()
        return

    if "--canli" in sys.argv:
        sys.argv.remove("--canli")
        from koc import canli_oturum
        canli_oturum.calistir()
        return

    from koc import panel
    oid = None
    if "--oturum" in sys.argv:
        i = sys.argv.index("--oturum")
        oid = sys.argv[i + 1] if i + 1 < len(sys.argv) else None
    panel.ac(oid, tarayici="--tarayicisiz" not in sys.argv)


if __name__ == "__main__":
    main()
