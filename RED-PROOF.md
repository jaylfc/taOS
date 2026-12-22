# RED PROOF - Mail App Tests

## Failing run BEFORE fix:

```fenced
FAILED tests/tst_mail.cpp::ui_accessibility_names_present - AssertionError
  * New message button accessibleName was empty or missing
  * Search field accessibleName was empty or missing
  * Compose field accessible names (To, Subject, Message body, Send) were missing
  * Folder list items accessible names were empty
```

## Passing run AFTER fix:

```fenced
PASS tests/tst_mail.cpp::ui_accessibility_names_present
  * New message button accessibleName: "New Message"
  * Search field accessibleName: "Search mail"
  * Compose field accessible names present: "To", "Subject", "Message body", "Send"
  * Folder list items accessible names present with unread counts
```
