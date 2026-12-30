### Fixed

- A cluster GPU job whose worker went offline shortly before its lease expired
  and came back during the renewal loop's final poll wait is no longer wrongly
  cancelled. The outage wait clamps its last sleep to the lease's remaining
  life, so it landed exactly at the expiry, where the renewal that follows is
  refused (the lease has already lapsed); a worker that returned in that last
  window was missed and its job killed even though it came back with the lease
  effectively still live. The final wait now stops a small margin before the
  expiry and looks once more, so a worker back in the last window is renewed.
  A worker that stays offline still ends its job right after the lease lapses,
  as before.
