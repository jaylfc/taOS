### Fixed

- Native desktop dock: right-clicking a running app whose launcher file has no "New Window" action (kitty, foot and many other terminals and editors) now offers **New window**. Choosing it starts the app again from its launcher line, which opens another window. Apps whose launcher file says they have a single main window still do not get the entry, and an app that is not running shows no New window entry, because clicking its icon opens it.
