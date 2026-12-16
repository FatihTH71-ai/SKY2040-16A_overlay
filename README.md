# SKY2040-16A Overlay

## TikTok Live Studio background controller support

The GitHub Pages overlay uses the browser Gamepad API, which can stop receiving
controller input when TikTok Live Studio's embedded browser is in the background.
The Windows companion reads the controller separately and opens a local capture
window. Controller data stays on this PC.

1. Install Python 3.10 or later on Windows.
2. Run `start_companion.bat`. On first launch it creates a virtual environment
   and installs the required packages. It opens the overlay in an Edge or Chrome
   app window with a bright green background.
3. In TikTok Live Studio, add a **Window capture** source and select the opened
   Edge/Chrome overlay window.
4. Add the **Chroma key** filter to that source and choose green (`#00ff00`) as
   the color to remove.
5. Keep the overlay window open and not minimized, and keep the companion
   console running while streaming. The GitHub Pages URL remains unchanged.
6. If button highlights need calibration, double-click the overlay background,
   click a displayed control, then press its matching controller button. Double-click
   the background again to exit setup.

The companion listens only on `127.0.0.1`; it does not expose controller input
to the local network.