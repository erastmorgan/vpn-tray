# SPDX-FileCopyrightText: 2026 erastmorgan
# SPDX-License-Identifier: MIT
import sys

if sys.platform == "darwin":
    from . import xray_macos  # noqa: F401  (registers backends)
else:
    from . import wgquick, happ, nm  # noqa: F401  (registers backends)
