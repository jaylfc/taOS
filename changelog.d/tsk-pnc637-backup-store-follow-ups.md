### Fixed

- **A restored backup keeps every key.** Two providers with the same name and address, for example one
  service with two accounts, both came back with the first key. Each entry now gets its own key again. Where
  taOS cannot tell two entries apart it leaves the key out and names the entry, so you can enter it.
- **Backups hide the password in more addresses.** An address such as a calendar or contacts link, whose path
  holds an email address, kept its password readable in the backup file.
- **Apps installed by early versions are closed to the network too.** Apps in the old apps folder were
  skipped when taOS limited app ports to this machine, and their network switch was missing.
