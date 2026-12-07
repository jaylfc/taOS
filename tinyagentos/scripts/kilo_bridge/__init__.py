"""taOS-Kilo bridge: taOS SSE in, kilo serve out.

A package of small modules, one job each:

- ``config``      environment configuration
- ``events``      pure mapping of kilo serve SSE events onto taOS reply kinds
- ``taos_client`` bootstrap, taOS SSE subscription, reply posting
- ``kilo_client`` kilo serve HTTP API (session, prompt_async, /event stream)
- ``main``        the loop that wires the two halves together

Delivery is live end to end: taOS pushes user messages over the agent's SSE
channel, the bridge forwards each turn to kilo serve with prompt_async, and
kilo serve streams its reply back over its own SSE endpoint. No polling.
"""
