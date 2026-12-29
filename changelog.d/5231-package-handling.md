### Security

- Installing, updating, enabling, disabling or removing an app or theme, and changing what an app may do, now needs an administrator. Members can still open and use everything that is installed, and see a clear message if they try to install something. Thanks to @ucsurf and @GarciaVillenaLuis for reporting this responsibly.
- An app package is now unpacked and checked in a separate place first. A refused package no longer changes the version you already have, and it can never write into another app's folder. Updating an app removes old program files and keeps what the app saved for you.
- Themes can only carry pictures and fonts. Other files are refused, and are no longer shown from themes installed earlier.
- The message archive, its settings and the one-tap setup of model backends and memory are for administrators only.
- The PDF reader behind the Library is updated (pypdf 7), which closes a known way for a specially made PDF to use up the machine's memory (CVE-2026-150312).
