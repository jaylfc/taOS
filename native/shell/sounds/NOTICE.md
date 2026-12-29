# Sounds: licence and provenance

The sound files under `theme/taos/` are original work of the taOS project, licensed
AGPL-3.0-or-later like the rest of the repository (and, to the extent anyone wants a
simpler grant for the audio alone, also CC0 1.0).

Every sound is synthesised by `gen_sounds.py` from sine partials, filtered noise and a
plucked-string model with fixed random seeds. No recording, sample, sound library or
file from the internet was used, and no existing sound set was copied or imitated.
`python3 gen_sounds.py --check theme/taos` proves the committed files are exactly what
the script produces.

Format: 48 kHz, mono, 16 bit PCM, 60 to 600 ms, peak at or below -1 dBFS, about -16 LUFS
(K-weighted, ungated, see the script). A few very peaky sounds (the tap, the block) sit
1 to 2 LU below that because the peak ceiling wins.

Sounds a person imports through Settings stay on their machine and are theirs; nothing
imported is shared or redistributed. Sounds from another installed theme (for example
Debian's `sound-theme-freedesktop`) are used from where that package put them, are never
copied into taOS, and keep their own licence.
