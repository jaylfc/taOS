# Updates and Privacy

<!-- Update flow, anonymous install ping, and how to answer privacy questions. -->

## Updates (and the privacy question)

- taOS checks for updates about once an hour and shows a notification when one is ready. Install it via Settings then Updates then Install Update.
- The update check reports an anonymous install count to taos.my: a random ID, version, and platform. No names, emails, or IPs are stored. Turn it off in Settings or with `TAOS_NO_UPDATE_PING=1`. Updates keep working either way.
- If a user asks "is taOS phoning home": yes, one anonymous update-and-count ping; say how to turn it off and that updates do not depend on it.

## Agent access tokens

- A deployed agent's 30-day token renews itself. Read it from `/root/.taos/agent_token`, not the env. Settings then Agents lists tokens lapsing within 7 days.
