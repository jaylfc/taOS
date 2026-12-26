### Added

- GPU resource bookings API: `POST/GET/DELETE /api/gpu/bookings` for creating, listing, and cancelling GPU/reservation bookings.
- Broker honours bookings: long jobs overlapping a booking on a device are refused and placed on another device; short jobs may fill gaps between bookings.
- Check API includes bookings: `GET /api/a2a/gpu/check` returns `upcoming_bookings` and `next_free_window`.
- Owner release/extend paths for held bookings.
- taosctl booking commands integrated with the API.
