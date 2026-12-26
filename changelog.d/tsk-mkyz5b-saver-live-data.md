### Added

- **Screensaver: the feed can change while the picture plays.** `Scene::Worker::setFeed` is thread safe and the new
  feed is drawn from the next frame on, so the person's agents update without restarting the screensaver. `Host::setFeed`
  passes a new feed to every window at once. The readable level counts in the very next frame too: a fall to `none`
  shows no name and no card at once, and a rise draws them again from the feed the person already has. (tsk-mkyz5b)
- **Screensaver: the person's real agents.** `SaverAccess` asks the node sign-in socket for a screensaver key while
  the desktop's own sign-in is the person's (owner-only session file, no signed-out mark), then reads the activity
  feed over http with that key. The key lives in memory only; the session token is never used, sent or logged.
  `SaverFeed` merges the answers: the clock offset from the hub's clock to the PC's, the pulses of the last hour for
  the ring, nodes and cards replaced by each answer, and the readable level set with the feed of the same answer.
  (tsk-mkyz5b)
- **Screensaver: the OLED screen setting.** The `oled` key of `~/.config/taos/power.json` (a bool, default on, set
  with `taos-power set oled on|off`) says whether the screen is an OLED one. On an OLED screen the clock, date,
  counts and ring are drawn only for a moment after movement; off, they are always drawn, also while locked. The
  saver reads the key at start and watches the file, and a missing or unreadable file reads as on. Settings > Lock
  and screen has the row "OLED screen". (tsk-mkyz5b)
- **Screensaver: the agents reach the picture.** The program starts the way in by itself and follows the lock state of
  the desktop: it counts as locked until KWin says otherwise, and on every change the names and texts go first and are
  asked for again. `taos-power set oled` now also reaches a running picture on its first change. (tsk-mkyz5b)
- **Screensaver: cards left, web in the middle, clock right.** On a wide screen the news cards have the left side and
  the clock with its counts the right one to themselves; the web, the agents, the services and the ring of the last hour
  keep to the middle between them, never narrower than 16:9. Usual and upright screens look as before. (tsk-mkyz5b)
- **Screensaver: everything evenly spaced.** Services and models are spaced evenly among themselves and the agents
  evenly between them, on every screen shape, with room for a glow and a name. Nobody moves when an agent comes or
  goes; a newcomer takes a free place or the one with the most room. (tsk-mkyz5b)
