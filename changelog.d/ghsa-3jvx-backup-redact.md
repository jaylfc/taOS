### Security
- The backup download (Settings > Backup & Restore) no longer contains secrets from the configuration: provider keys, tokens, passwords, webhook addresses, environment and header values, and keys written inside an address or a command. When in doubt a value is left out, so keep your own copy of your keys.
  Settings > Backup & Restore now says what a backup leaves out.
- Restoring a backup keeps a key saved on this machine only for an entry whose name and address are unchanged. Any other entry comes back without its key, and the answer names it so you can enter the key again. Backups made with an earlier version still restore, but they contain your keys: delete old copies you do not need, and replace keys from a backup you have shared.
