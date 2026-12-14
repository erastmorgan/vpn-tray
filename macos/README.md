# Erast VPN for macOS

Use the Apple Silicon (`arm64`) or Intel (`x86_64`) package on macOS 13 or later. Open the
`.pkg` and install the application and its system component. Open **Erast VPN** from Applications.
Development builds use ad hoc application signatures and an unsigned installer. The packages are
intended for evaluation before a Developer ID signing and notarization setup is available.

Click the shield in the macOS menu bar. Click a profile to connect it, or click it again to disconnect.
Open the main window to see the profile list, rename profiles or delete a disconnected profile through
its context menu. **Add profile…** imports an Xray JSON file containing one VLESS / mKCP outbound with
post-quantum VLESS encryption. The existing Erast profile is imported once if the previous local
controller is present and the new profile store is empty. Administrator authentication is required to
change the active system tunnel by default. From a source checkout, a local administrator can opt in
to passwordless operation for one account with
`sudo /bin/bash macos/enable-passwordless.sh "$(id -un)"`. The rule is scoped to the installed
Erast VPN helper and its connect and disconnect arguments. Re-check the connection on another network if UDP to the VPN server
is unavailable.

Linux and macOS use the same profile manager, Qt window, tray commands and color palettes.
The **Color scheme** menu includes System, Light, Dark and imported KDE `.colors` files.
Profiles and custom palettes stay in local user storage. macOS requires the Xray backend supplied in the
package. The Linux backend and kill-switch options are documented in the root README.

To add a backend, implement the shared `Backend` interface and register the backend for its platform.
Use `auto_discover = False`, `import_extensions` and `import_profile()` for file-based profiles.
The window and menu discover registered importers automatically. Only the macOS Xray backend is
registered on macOS today.

Build locally on macOS:

```sh
python3 -m pip install -r macos/requirements-build.txt
make macos
```

GitHub Actions publishes per-architecture installers and the Linux package as workflow artifacts.
A version tag can publish those outputs to GitHub Releases after both platform jobs pass.
