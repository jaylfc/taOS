### Changed

- Model archive promotion now COPIES an archived model into the home and KEEPS the archive copy; removing the archive copy happens only when a person asks. The notification says "Copied from the archive", not "Moved from archive". A model already in the home is not copied again, and a copy that does not fit is refused with a plain reason before it starts. The full copy runs off the event loop (asyncio.to_thread), so a worker join no longer blocks on it.
- A damaged storage-homes file no longer stops the controller from starting. Reads fall back to the install default; writes to homes are refused with a plain reason. GET /api/storage/content says what is wrong (503 with the fault) instead of a bare 500. An entry without a home is refused, not silently sent to the system disk.
- A single-file model download (POST /api/models/download) now lands in the chosen home behind the same "drive is connected" check, not the legacy data/models folder. Listing keeps the old folder. New LoRA adapters go to the home's loras/ folder; the old roots are searched for reading only.
- A storage drive id never contains a kernel device name. A serial number without a filesystem UUID is not adopted (the id would change after a reboot); the partition's own UUID (PARTUUID) is used instead.
- durable_move syncs every newly created parent folder, not only the direct one, and removes a leftover .moving folder only when it carries taOS's own marker.
- connected: a link inside a home that points at another disk is resolved before the drive check, so it cannot carry data onto a drive nobody asked to write to.
- StorageAreaStore.adopt takes the write lock up front (BEGIN IMMEDIATE), so two adopts at the same moment queue instead of one silently losing the row.
- Uninstalling an mlx model now searches the older roots too, so a manifest installed before the home moved is found instead of answering success with 0 files deleted.
