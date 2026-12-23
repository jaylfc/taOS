### Fixed

- A newer Allow for a machine name takes the place of one not collected yet, and
  Remove also takes back an answered request that is still on its way.
- Cards and notifications that could not be cleared everywhere are tried again,
  also old pairing notifications behind many newer ones, and the note about an
  Allow that could not be applied is written once.
- A change to a device's rights is no longer undone on screen by an older read.
- The machine list can no longer show a machine twice while it is collecting,
  sessions stored before an update keep their start time, and an address with
  non-ASCII letters is checked at the same host the collector sends to.
- Two asks from one machine at the same moment leave one question, and an ask
  that is refused leaves the earlier one in place.
- Questions about a machine are taken away also when a step failed half way or
  an account is removed meanwhile, and nothing a removed account's machine sent
  is kept.
- A request that runs out just as the machine comes for it is answered as
  expired.
- A re-made container keeps its record when the database is busy, and is served
  at once even at the limit of containers.
- The set-up command says when it no longer keeps a pinned certificate.
