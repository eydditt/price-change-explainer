# Windows installer

The 64-bit Windows setup executable contains Python and the app dependencies, Flask templates and assets, the fictional sample and an empty vendor alias table. Setup and its checksum are release assets. [Build instructions](../DEVELOPING.md)

## Clean Windows acceptance

1. Use Windows 10 or 11 without Python, Node.js or Docker. Download setup and its checksum from the release.
2. Compare the SHA-256 checksum, install under a standard user account and launch from the Start menu.
3. In first-time setup, choose **Use sample data** and **Save and start** with the key blank.
4. Open all three products. Inspect a supplier citation, an increase and decrease, a missing reason, the quality page and a CSV export. Generate the offline explanation.
5. Close, reopen and check that the selection persists and the dashboard restarts. Uninstall and confirm that keeping settings and reports is the default.
6. Record the installer checksum and Windows build. Test an approved provider separately if live AI verification is needed.

The unsigned installer may show a Windows reputation prompt. Settings go under `%APPDATA%\PriceChangeExplainer`, and reports under `%LOCALAPPDATA%\PriceChangeExplainer\reports`.
