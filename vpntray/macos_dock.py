# SPDX-FileCopyrightText: 2026 erastmorgan
# SPDX-License-Identifier: MIT
"""Change the Dock visibility of the Cocoa application on the GUI thread."""
from ctypes import CDLL, CFUNCTYPE, c_bool, c_char_p, c_long, c_void_p
from functools import lru_cache

REGULAR = 0
ACCESSORY = 1


@lru_cache(maxsize=1)
def _application():
    runtime = CDLL("/usr/lib/libobjc.A.dylib")
    runtime.objc_getClass.argtypes = [c_char_p]
    runtime.objc_getClass.restype = c_void_p
    selector = runtime.sel_registerName
    selector.argtypes = [c_char_p]
    selector.restype = c_void_p
    send_object = CFUNCTYPE(c_void_p, c_void_p, c_void_p)(("objc_msgSend", runtime))
    send_policy = CFUNCTYPE(c_bool, c_void_p, c_void_p, c_long)(("objc_msgSend", runtime))
    read_policy = CFUNCTYPE(c_long, c_void_p, c_void_p)(("objc_msgSend", runtime))
    app = send_object(runtime.objc_getClass(b"NSApplication"), selector(b"sharedApplication"))
    return app, send_policy, selector(b"setActivationPolicy:"), read_policy, selector(b"activationPolicy")


def set_dock_visible(visible: bool) -> None:
    app, change, command, _, _ = _application()
    change(app, command, REGULAR if visible else ACCESSORY)


def dock_is_visible() -> bool:
    app, _, _, read, query = _application()
    return read(app, query) == REGULAR
