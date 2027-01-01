### Added

- Phones and other paired devices now show your own names, colours, labels, groups and order for agents, and leave out the ones you hid (`/api/device/v1/state` and `/api/device/v1/events`). Named, grouped or ordered outside agents stay listed as `offline` past the 7-day window, and the 64-agent limit keeps arranged agents before unarranged ones. When you have no view saved, the response is unchanged.
