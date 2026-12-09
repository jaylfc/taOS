### Added
- amd64 installer ISO: official Debian 13 netinst remastered with taOS preseed and first-boot unit that runs the taOS installer in local desktop mode
- `build-iso.sh --unattended` (VM/CI tests only): appends a fully automated preseed (locale en_US, keyboard us, guided whole-disk partitioning on the first disk, test user `taos` with password `password`, root disabled, no prompts) and makes the auto-install boot entry the default with a short timeout; the default ISO stays interactive
