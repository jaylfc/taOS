### Fixed

- A2A bus messages: since=0 is no longer forwarded to the bus (which rejected it with 400), and a bus 4xx is reported to the caller, not hidden as an empty list.
