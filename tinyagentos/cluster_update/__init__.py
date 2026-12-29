"""One saved plan that updates the controller first, then each worker, one by one.

``store``       the plan on disk: one plan at a time, enforced by the database.
``git``         which commit is the target, and which of two commits is newer.
``reports``     what each worker last said about itself (heartbeat).
``controller``  the controller's own step.
``worker``      a worker's step.
``runner``      picks the next device and keeps going after a restart.
``service``     what the routes, the heartbeat and the start-up call.
``view``        how a plan is shown.
``legacy``      the older "update all workers" answer on top of the plan.

Desktops and phones get a step module of their own, registered in
``runner.STEPS`` under their device kind; nothing is built for them here.
"""
