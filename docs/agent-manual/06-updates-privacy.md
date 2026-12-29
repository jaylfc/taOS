# Updates and Privacy

<!-- Update flow, anonymous install ping, and how to answer privacy questions. -->

## Updates (and the privacy question)

- taOS checks for updates about once an hour and shows a notification when one is ready. Install it via Settings then Updates then Install Update.
- One update for everything: `taosctl update all` (admin) updates the controller first, then each worker, one by one, and goes on by itself after the controller's restart. `taosctl update status` shows every device. If one fails, the rest keep their version until the owner picks `retry`, `leave-out <device>` or `stop`. You may read the status; starting and deciding are the owner's: ask in Decisions. Desktops and phones still update on their own.
- The update check reports an anonymous install count to taos.my: a random ID, version, and platform. No names, emails, or IP addresses are stored. Turn it off in Settings or with `TAOS_NO_UPDATE_PING=1`. Updates keep working either way.
- If a user asks "is taOS phoning home": answer yes, exactly one anonymous update-and-count ping, how to turn it off, and that updates do not depend on it.
