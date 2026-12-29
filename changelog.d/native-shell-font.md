### Fixed

- **The desktop shell is drawn in Inter again.** The bar, dock, launcher, overview and pop-up notifications gave Qt a
  list of fonts as if it were one name. Qt found no such font and used a plain fallback, so the shell did not match the
  apps and the window titles. taOS now picks the first font of the list that is installed. A theme's own font, also one
  that comes with the theme, still goes first.
- App pictures in pop-up notifications are round, like the ones of people and agents.
