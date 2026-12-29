"""Public POS entry point with optional private LAN Watch pairing."""
import os
import sys


def smoke():
    import numpy as np
    from PySide6.QtWidgets import QApplication
    from mac_app import native
    from mac_app.app import Dashboard
    from mac_app.capture import RepeatGuard
    from mac_app.watch_relay import _context
    from macpulse.pos_decoder import POSDecoder

    app = QApplication([])
    window = Dashboard(public=True)
    window.show()
    app.processEvents()
    native.bridge()
    if (window.model.currentData() != "pos" or window.train.isEnabled()
            or window.relay.isEnabled() or window.session.camera_category or window.proc):
        raise RuntimeError("Unsafe public defaults")
    # Simulate live controls and initialize TLS without opening a camera or listener.
    window.proc = object()
    window.controls()
    if (window.relay.text() != "Link iPhone" or not window.relay.isEnabled()
            or window.receiver is not None or window.train.isEnabled()):
        raise RuntimeError("Watch pairing unavailable during capture")
    window.proc = None
    window.controls()
    _context()
    decoder = POSDecoder()
    blank = RepeatGuard(decoder).push(np.zeros((200, 200, 3), dtype=np.uint8), 0)
    if blank["bpm"] is not None:
        raise RuntimeError("Unexpected estimate without a face")
    decoder.reset()
    rgb = np.random.default_rng(17).normal(0, .25, (600, 3, 3)) + [165, 122, 95]
    rgb += np.sin(np.arange(600)*np.pi/10)[:, None, None] * [.12, .55, .08]
    decoder.batch.extend((i/30, colors, set()) for i, colors in enumerate(rgb))
    decoder._evaluate(0)
    if decoder.reading["bpm"] != 90:
        raise RuntimeError("Experimental POS self-check failed")
    window.close()
    print("Experimental local POS OK (90 BPM synthetic, Link iPhone and TLS ready, camera closed)")


def launch():
    if sys.argv[1:] == ["--capture"]:
        from mac_app.capture import main
    else:
        if sys.argv[1:] == ["--check"]:
            os.environ["QT_QPA_PLATFORM"] = "offscreen"
            return smoke()
        from mac_app.app import main
    return main(public=True)


if __name__ == "__main__":
    sys.exit(launch())
