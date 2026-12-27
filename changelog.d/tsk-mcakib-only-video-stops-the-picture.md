### Fixed

- **Only a playing video stops the screensaver**: a program that asked to keep the screen awake, such as a chat app, used to end the screensaver, and the screen did not lock either. Now only a video does that. Music, a call or a download still keeps the computer from going to sleep; when it is finished, the sleep time counts again from the start.
- **The screensaver also runs on a locked screen while a video is open behind it.**
- `taos-power status` names each program that asks to keep the screen awake, and says whether it counts as a video.
