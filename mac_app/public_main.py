"""Public entry point. The UI sandbox is inherited by its capture child."""
import ctypes
import os
import sys


def restrict_network():
    profile = b"""
    (version 1)
    (allow default)
    (deny network*)
    (allow network-outbound (remote ip "localhost:*"))
    (allow network-bind network-inbound (local ip "localhost:*"))
    (deny mach-lookup (global-name "com.apple.dnssd.service"))
    """
    init = ctypes.CDLL(None).sandbox_init
    init.argtypes = ctypes.c_char_p, ctypes.c_uint64, ctypes.POINTER(ctypes.c_char_p)
    error = ctypes.c_char_p()
    if init(profile, 0, ctypes.byref(error)):
        raise RuntimeError(f"Cannot restrict networking: {error.value!r}")


def smoke():
    import numpy as np
    from PySide6.QtWidgets import QApplication
    from mac_app import native
    from mac_app.app import Dashboard
    from mac_app.capture import RepeatGuard
    from macpulse.pos_decoder import POSDecoder

    app = QApplication([])
    window = Dashboard(public=True)
    window.show()
    app.processEvents()
    native.bridge()
    if (window.model.currentData() != "pos" or window.train.isEnabled()
            or window.relay.isEnabled() or window.session.camera_category or window.proc):
        raise RuntimeError("Unsafe public defaults")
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
    print("Experimental local POS OK (90 BPM synthetic, camera closed)")


def launch():
    if sys.argv[1:] == ["--capture"]:
        from mac_app.capture import main
    else:
        restrict_network()
        if sys.argv[1:] == ["--check"]:
            os.environ["QT_QPA_PLATFORM"] = "offscreen"
            return smoke()
        from mac_app.app import main
    return main(public=True)


if __name__ == "__main__":
    sys.exit(launch())
