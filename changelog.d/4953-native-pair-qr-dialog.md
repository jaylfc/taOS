### Added

- **Pair a small device by QR code (native desktop).** When a small device asks to pair with your controller, a
  "Pair a new device" window now appears on your main screen by itself. It shows the name the device gave, its type
  and address, a 6-digit code and a large QR code. Scan the code with the device, check that both show the same 6
  digits, then click **Approve**.
  - **Why:** pairing now needs the device to see your screen before it can be approved, and you should not have to
    go looking for the request.
  - **What the device may do:** after the scan you can switch on "See your coding sessions" and "See your tasks"
    before approving. Both start off. Without them the device can see your agents and answer questions.
  - **Devices without a camera:** the window shows a PIN to type on the device in place of the QR code, then asks
    "PIN entered. Allow <name>?". Needs a controller with PIN pairing.
  - **Devices without a camera:** the window shows a PIN to type on the device in place of the QR code, then asks
    "PIN entered. Allow <name>?". Needs a controller with PIN pairing.
  - **How:** there is nothing to set up. Approve stays inactive until the scan. **Deny** or Esc refuses the request.
    The window appears without the keyboard, so your typing stays where it was:
    click it or press Super+Alt+P, then Tab moves between the controls, Return or Space presses, Esc denies.
  - **Locked screen:** nothing is shown while the desktop is locked; a waiting request appears after unlock.
  - **Screen readers and agents:** every line and button state is readable. Approve has no press action in the
    accessibility tree and no command: approving is a person's own act. The text inside the QR code is not readable
    from the tree, the logs or the clipboard.
  - **Upgrade:** the dialog is part of the desktop bar. The next full desktop update carries it. To put it into a
    running desktop: `sudo native/kwin/install-pairing-dialog.sh <built taos-bar>`; to go back:
    `sudo native/kwin/install-pairing-dialog.sh back`.
  - **Limitations:** needs a controller with the QR pairing routes. Where the controller will not hand out the code
    over your connection, the window says where to open taOS instead. The phone shell has no such window.
