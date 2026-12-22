"""taOS-Grok Build bridge: taOS SSE in, one headless ``grok`` run per turn out.

A package of small modules, one job each:

- ``config``      environment configuration
- ``grok_cli``    one grok turn (argv, child env, JSON reply parsing)
- ``events``      pure mapping of a grok reply onto taOS reply kinds
- ``main``        the loop that wires taOS and grok together

``taos_client``, ``convlock``, ``dedup`` and ``identity_gate`` are vendored
byte-identical from ``kilo_bridge`` (the deployer pushes only this directory's
.py files into the container); a drift-guard test keeps them identical.
"""
