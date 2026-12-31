### Fixed

- Signing in to your taOS account no longer signs you out of the device, and the sign-in no longer ends with "Unexpected response from the account service". Both used a session cookie with the same name; the account's cookies now have names of their own.
- Apps, agents and shortcuts that taOS shows through its own address never get the cookie of your taOS account, and they cannot set it.
- An app that sets several cookies at once keeps all of them.
- After this update you sign in to your taOS account once more on each device. Your sign-in on the device itself stays.
