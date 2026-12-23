"""Storage areas: see the machine's drives and say what each one holds.

Phase 1a (tsk-orduod) is read-only plus bookkeeping: a local inventory,
adopting an already-mounted filesystem, and stored homes for content kinds.
Nothing in this package mounts, formats, unlocks or writes fstab/unit files.
"""
