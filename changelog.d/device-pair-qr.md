### Added

- Pair a small device by QR code. When an embedded device (such as a Slate) asks
  to pair, the owner's signed-in desktop shows a dialog with its name, address,
  code and a QR code. Scan it with the device, then choose Approve or Deny.
  Closing the dialog denies the request, and a denied address opens no new
  dialog for 10 minutes. The QR code is shown only over https, on the controller
  itself or over Tailscale.
- For device and dialog builders: `POST /api/devices/pair-requests/{id}/scan`,
  `GET /api/devices/pair-requests/active`,
  `POST /api/devices/pair-requests/{id}/decision` and the event
  `device_pair_request` (see `docs/device-api-v1.md`, "Pairing by QR code").
- A paired device can remove its own pairing with `DELETE /api/device/v1/self`:
  its key stops working and it leaves your device list.

### Changed

- An embedded device can no longer be approved by comparing the six-digit code
  alone: it has to scan the QR code first, whichever screen you answer from.
  Phones and watches pair as before. Existing paired devices are not affected,
  and the pairing database gains its new columns when the controller starts.
