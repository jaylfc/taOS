### Security
- The Terminal app's connection to this machine now needs an admin session, the host's local token or the built-in taOS agent. Other signed-in members are refused before any shell starts.
- The Terminal app's connection is accepted only from the taOS desktop's own address, so a page served from another site or another port of this machine cannot open it with a signed-in admin's browser.
- The GitHub browser now needs an admin: its requests use this install's own GitHub account, so other members are refused instead of acting as it.
