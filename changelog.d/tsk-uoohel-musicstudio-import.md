### Added

- Music Studio: a track made in **Compose** can now be brought into the current song with **Add to song**. It appears as a new, selected track in the Studio, drawn in its lane as a waveform with its length, and it plays, stops, mutes, solos, pans and follows the volume slider like any other track. An audio track has no notes, so the instrument picker and the note editor are not offered for it. On a narrow window or a phone the button sits on its own full-width row under the player. The button is a normal keyboard control (Tab to it, then Enter or Space). There is no separate API or command for it yet.
- While an imported file is still loading, the track says so, and Play waits for it (Stop cancels the wait). If the file cannot be loaded, the track and a line under the transport say which one, the rest of the song still plays, and **Try again** fetches it again.
- **Export > Download .wav** includes imported audio, also when it is the only track, and covers its whole length. If a track that would be heard cannot be loaded, nothing is exported and the message names it.
- **Export > Download .mid** cannot carry audio: imported tracks are left out and a message names them.
- Save keeps the track with the song as a link to the generated file, not a copy of the audio.
- Known limitation: on a phone-width screen the Studio's side panels leave no room for the timeline, so the lane cannot be seen there (this was already so before this change).
