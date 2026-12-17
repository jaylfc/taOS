### Added

- Settings: a Graphics & memory page. See every graphics card with its memory in use, and choose for each app, engine, model or app in an app group whether it can use any card or only the cards you pick, with a memory limit under Advanced. Apps in app groups are set through `taos-appgroups placement set|clear <app-id>`, with cards matched by the uuid this computer's driver gives them; a card this computer cannot hand to an app is shown as not available. Changes are confirmed first, say in plain words what they do, and never restart anything for you.
