### Changed

- **Memory has the new look.** The web Memory app now has the same pages and words as the native one: Overview, Sessions, How it works, Agents and Settings, with a list and then a page on a phone, right-click and long-press menus, and a calendar that works with the arrow keys and Page Up and Page Down. Overview says whether memory is working and what needs attention. A session reads as plain text, at most 100 events, with common secrets hidden. A member reads sessions; pages that need an administrator say so. Agent memory choices are saved as they are changed. Settings keeps the capture choices and the memory store in the Settings app, one press away. No API or data changes, nothing to upgrade, and nothing in the app deletes a memory.
- Known limits: the choices kept for an agent are a record only, because the memory service does not act on them yet. A sort cannot be followed step by step or stopped, and only one window knows that it is running.

### Fixed

- **Rebuild and date ranges sort what they say.** "Rebuild Full Index" sorted only yesterday; it now rebuilds every kept day, after a question. A range with no last day also sorted only yesterday; it now runs to today. A run with a failed step is no longer reported as a success.
- **Agent memory settings are no longer overwritten when they could not be read.** Nothing can be changed until they have been read, and there is a Try again.
- **No more made-up numbers.** The dashboard read values that are never sent and showed them as zero or a dash. They are gone, and a value that could not be read is said to be not known.
