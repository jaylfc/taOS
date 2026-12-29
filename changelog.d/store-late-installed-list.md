### Fixed

- Native Store: an app removed right after it was installed no longer comes back as "Installed". The Store
  asks the controller for the list of installed apps after every install and removal; an answer made before
  the removal could arrive after it and undo it on the screen until the next refresh. Only the newest
  request counts now. Nothing to do after the update.
