### Fixed: only video inhibit stops the screensaver

- `is_video(application, reason)` function determines video requests: "Video Wake Lock" (Chromium), "Playing video"/"video-playing" (Firefox), or video player apps (mpv, vlc, org.videolan.VLC, haruna, celluloid, totem, kodi)
- Non-video requests no longer pause timers or stop the picture; they only hold back sleep
- Video requests still pause timers and stop the picture as before
- `taos-power status` lists each held request with its program and "video" or "other" tag
