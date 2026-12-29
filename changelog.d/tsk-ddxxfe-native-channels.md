### Added

- Native client: channel calls (`Client::channels()`, the `channels.*` operations and
  `Taos::Channels`): list, kinds, running connectors, saving a token as a secret, add, switch
  and remove. A channel's settings are never printed.

- **Channels on the native desktop** (`my.taos.channels`, command `taos-channels`). Channels could
  only be looked after in the web app. The app lists them under the agent they reach, with a
  picture for each kind and each one's state as an icon and a word (On, Off, Needs attention, Not
  known), and adds, changes, switches and removes them (removal asks first and names it). A
  token is typed once into a hidden field, saved in Secrets and never shown again; the form is emptied
  when it is saved, closed, or the person signs out. While the list is read, when it is empty and when
  it cannot be read, the window says so and what to do. Desktop and full
  phone view, light and dark. Keyboard: Ctrl+N new, F5 or Ctrl+R read again, Escape back. Deep links
  `--item <id>` and `--page new|new:<kind>|edit|remove`.

- Known limits, all from the controller: saving a channel does not start it, and switching one off does
  not stop one that runs (the app shows "Needs attention"); whether messages get through is not
  reported, so the app never says a channel works; no last problem is
  recorded and there is no test; only an administrator can save a token or set a secret field; a replaced token stays in Secrets.
  A kind that needs a new secret is therefore closed to a member; their page says
  "Only an administrator can set this".

### Fixed

- Native apps: a long line in an empty state no longer widens the side column and cuts its add button
  and search box off at the edge.
