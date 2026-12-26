### Added

- **Screensaver: the feed can change while the picture plays.** `Scene::Worker::setFeed` is thread safe and the new
  feed is drawn from the next frame on, so the person's agents update without restarting the screensaver. `Host::setFeed`
  passes a new feed to every window at once. The readable level counts in the very next frame too: a fall to `none`
  shows no name and no card at once, and a rise draws them again from the feed the person already has. (tsk-mkyz5b)