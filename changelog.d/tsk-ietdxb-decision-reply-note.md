## Added

- Decision toasts for approve/deny decisions now show an inline reply field. Clicking Approve or Deny sends the selected value; if a note is typed, the value and note are sent together in one `POST /api/decisions/{id}/answer` request (`tinyagentos/routes/decisions.py` already accepts `note`). Plain text alone never answers a decision. Session-only decisions (for example device pairing) still show no toast action buttons.
