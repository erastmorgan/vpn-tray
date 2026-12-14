#!/bin/bash
# SPDX-FileCopyrightText: 2026 erastmorgan
# SPDX-License-Identifier: MIT
set -euo pipefail

cd "$(dirname "$0")/.."
root=$PWD
python=${PYTHON:-python3}
host_arch=$("$python" -c 'import platform; print(platform.machine())')
arch=${TARGET_ARCH:-$host_arch}
version=$("$python" -c 'import vpntray; print(vpntray.__version__)')
case "$arch" in
  arm64)
    asset=Xray-macos-arm64-v8a.zip
    digest=233f0c66681cd0726f81a6b2b6ed6a5710869e312047b522e46ed53035bebd26
    ;;
  x86_64)
    asset=Xray-macos-64.zip
    digest=488963e676e06f5e48547f9dd38116aaca8de4234959b4272ae8f284e658dfd0
    ;;
  *) printf 'Unsupported macOS architecture: %s\n' "$arch" >&2; exit 1 ;;
esac
mkdir -p dist
work=$(mktemp -d "$root/dist/.macos-build.XXXXXX")
trap 'rm -rf "$work"' EXIT
curl -fsSL --retry 2 --max-time 120 \
  "https://github.com/XTLS/Xray-core/releases/download/v26.11.9/$asset" -o "$work/xray.zip"
printf '%s  %s\n' "$digest" "$work/xray.zip" | shasum -a 256 -c

QT_QPA_PLATFORM=offscreen "$python" macos/app_icon.py "$work/ErastVPN.iconset"
iconutil -c icns "$work/ErastVPN.iconset" -o "$work/ErastVPN.icns"

"$python" -m PyInstaller --noconfirm --windowed --name ErastVPN --icon "$work/ErastVPN.icns" \
  --osx-bundle-identifier net.backendgroup.xray-vpn.controller --target-arch "$arch" \
  --paths "$root" --specpath "$work" --workpath "$work/build" --distpath "$work/dist" \
  "$root/macos/app.py"

app="$work/Erast VPN.app"
mv "$work/dist/ErastVPN.app" "$app"
payload="$work/payload"
system="$payload/Library/Application Support/Erast VPN"
daemons="$payload/Library/LaunchDaemons"
licenses="$app/Contents/Resources/licenses"
mkdir -p "$system" "$daemons" "$licenses" "$payload/Applications"
unzip -p "$work/xray.zip" xray > "$system/xray"
unzip -p "$work/xray.zip" LICENSE > "$licenses/Xray-core.txt"
chmod 755 "$system/xray"
install -m 755 macos/run-vpn "$system/run-vpn"
install -m 755 macos/privileged.sh "$system/vpn-helper"
install -m 644 macos/io.github.erastmorgan.vpntray.tunnel.plist "$daemons/"
xcrun swiftc -O -target "$arch-apple-macos13.0" macos/TunnelSupport.swift -o "$system/tunnel-support"
codesign --force --sign - "$system/tunnel-support"
cp LICENSE "$licenses/vpn-tray.txt"
cp THIRD-PARTY.md "$licenses/"
"$python" - "$app/Contents/Info.plist" "$licenses" "$version" <<'PY'
import importlib.metadata
import pathlib
import plistlib
import shutil
import sys

info, licenses = map(pathlib.Path, sys.argv[1:3])
with info.open("rb") as file:
    values = plistlib.load(file)
values.update(CFBundleName="Erast VPN", CFBundleDisplayName="Erast VPN",
              CFBundleShortVersionString=sys.argv[3], CFBundleVersion=sys.argv[3],
              LSMinimumSystemVersion="13.0", LSUIElement=False)
with info.open("wb") as file:
    plistlib.dump(values, file)

for distribution in ("PySide6-Essentials", "shiboken6", "pyinstaller"):
    package = importlib.metadata.distribution(distribution)
    target = licenses / distribution
    for entry in package.files or ():
        if ".dist-info" in str(entry) and (
            entry.name.lower().startswith(("license", "copying", "notice"))
            or "licenses" in entry.parts
        ):
            target.mkdir(exist_ok=True)
            shutil.copyfile(package.locate_file(entry), target / entry.name)
PY
codesign --force --deep --sign - "$app"
codesign --verify --deep --strict "$app"
for executable in "$app/Contents/MacOS/ErastVPN" "$system/xray" "$system/tunnel-support"; do
  /usr/bin/lipo "$executable" -verify_arch "$arch"
done
if [[ "$host_arch" == "$arch" ]]; then
  QT_QPA_PLATFORM=offscreen VPN_TRAY_CONFIG_DIR="$work/smoke-config" "$app/Contents/MacOS/ErastVPN" --self-test --language=ru
  QT_QPA_PLATFORM=offscreen VPN_TRAY_CONFIG_DIR="$work/smoke-config" "$app/Contents/MacOS/ErastVPN" --self-test --language=en
fi
mv "$app" "$payload/Applications/Erast VPN.app"
pkgbuild --root "$payload" --identifier io.github.erastmorgan.vpntray \
  --version "$version" --install-location / --ownership recommended \
  "$root/dist/Erast-VPN-macOS-$arch.pkg"
printf 'dist/Erast-VPN-macOS-%s.pkg\n' "$arch"
