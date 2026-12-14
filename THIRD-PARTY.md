# Third-party software

The Linux package uses software installed separately, each under its own license:

| Software | Used for | License |
|---|---|---|
| [Happ](https://happ.su) | Xray-based client (VLESS/VMess/Trojan/…) driven via its deeplinks | proprietary (FlyFrog LLC) |
| [AmneziaWG tools](https://github.com/amnezia-vpn/amneziawg-tools) | `awg-quick` | GPL-2.0 |
| [WireGuard tools](https://www.wireguard.com/) | `wg-quick` | GPL-2.0 |
| [NetworkManager](https://networkmanager.dev/) | other VPN types | GPL-2.0+ |
| [nftables](https://netfilter.org/projects/nftables/) | kill switch | GPL-2.0 |
| [openresolv](https://roy.marples.name/projects/openresolv/) | DNS for tunnels | BSD-2-Clause |
| [PyQt5](https://riverbankcomputing.com/software/pyqt/) | details window / fallback tray icon | GPL-3.0 (or commercial) |
| KDE Plasma / Kirigami | system-tray applet runtime | LGPL |

Icons in `plasmoid/contents/images/` are original work released under MIT. The applet also uses
icons from the user's installed icon theme (e.g. Breeze, LGPL-3.0) at runtime.

Note: PyQt5 is GPL-licensed. vpn-tray imports it at runtime only; if you distribute a combined
work that includes PyQt5, the terms of PyQt5's license apply to that distribution.

## macOS installer

The installer contains the PySide6 Essentials and Shiboken6 6.10.2 wheels (Qt for Python LGPL/GPL
builds), Qt libraries, the Python runtime, the PyInstaller loader, and the Xray-core 26.11.9 binary.
The app bundle includes available distribution license texts in `Contents/Resources/licenses`.
Qt libraries and application resources are dynamically linked and are not combined with Xray;
the app invokes Xray as a separate process.

* [Qt for Python 6.10.2 source and distribution files](https://pypi.org/project/PySide6-Essentials/6.10.2/)
* [Qt 6.10.2 source archives](https://download.qt.io/official_releases/qt/6.10/6.10.2/submodules/)
* [Python source](https://www.python.org/downloads/source/)
* [PyInstaller loader source and license](https://github.com/pyinstaller/pyinstaller/tree/v6.22.0)
* [Xray-core 26.11.9 source and release archives](https://github.com/XTLS/Xray-core/releases/tag/v26.11.9)
