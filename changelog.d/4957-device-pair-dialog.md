### Added

- Pair a small device from any signed-in desktop or phone screen: when it asks, a
  dialog opens by itself with its name and a QR code to scan, or a PIN to type on
  a device without a camera. Approve unlocks once the device has sent the code
  back. The code is shown only over https, on the controller itself or over
  Tailscale.
- When a small device has no secure page to read the code from, the dialog offers
  one. You can switch on "See your coding sessions" and "See your tasks" while
  approving. After five wrong codes the dialog says so, and the device is told
  whether you closed the dialog or refused it.
- The dialog closes on every signed-in page once the request is answered on any
  of them, and the request's toast and bell entry go with it.
- Switches that are off are easier to see in both themes.
