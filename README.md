# SKY2040-16A Overlay

## TikTok Live Studio background controller support

The GitHub Pages overlay uses the browser Gamepad API, which can stop receiving
controller input when TikTok Live Studio's embedded browser is in the background.
The Windows companion reads the controller separately and serves the overlay
locally.

1. Install Python 3.10 or later on Windows.
2. Run `start_companion.bat`. On first launch it creates a virtual environment
   and installs the required packages.
3. Add `http://127.0.0.1:8765` as a browser source in TikTok Live Studio.
4. Keep the companion console running while streaming. The overlay still works
   directly from GitHub Pages in a normal, foreground browser.
5. If button highlights need calibration, double-click the overlay background,
   click a displayed control, then press its matching controller button. Double-click
   the background again to exit setup.

The companion listens only on `127.0.0.1`; it does not expose controller input
to the local network.