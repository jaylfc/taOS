### Fixed

- Model services added, edited or removed through the Providers UI now reach the
  backend catalog and the fallback list immediately, without a controller
  restart. Previously the catalog and fallback kept the list they took at
  start-up, so a provider added while the controller was running was invisible
  to routing and a removed one stayed routable until the next restart.
