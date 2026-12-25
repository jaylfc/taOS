### Fixed
- `_send_one_device` in `tinyagentos/notifications_push.py` now re-reads the device from the store right before sending, so that changes to a device's push token, block status, or account can be captured during fan-out. This fixes three issues:
  1. A phone's account being removed while a notice is being sent no longer causes that phone to receive the alert.
  2. A phone's push address changing while a notice is being sent no longer causes the notice to go to the old address while the new one misses it.
  3. After a 410 response clears a push address, a subsequent block + re-registration with the same address is properly recognised as blocked (test 4: 410 without a block + re-registration still works).
