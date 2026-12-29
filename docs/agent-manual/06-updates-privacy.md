# Updates and Privacy

<!-- Update flow, anonymous install ping, and how to answer privacy questions. -->

## Updates (and the privacy question)

- taOS checks about once an hour and notifies about updates. Install: Settings, Software update, Install Update.
- Controller and all workers: `taosctl update all` (admin), then `update status`. After a failure, ask the owner in Decisions.
- The update check reports an anonymous install count to taos.my: a random ID, version, and platform. No names, emails, or IP addresses are stored. Off: Settings or `TAOS_NO_UPDATE_PING=1`. Updates keep working either way.
- "Is taOS phoning home?": yes, only this anonymous ping; say how to turn it off.
