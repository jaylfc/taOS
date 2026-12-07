### Fixed
- kilo-bridge: a user_message redelivered while its turn was still streaming started a second turn and doubled the reply stream: the dedup guard now marks the id at task entry instead of in finally.
- kilo-bridge: the SSE loop dispatched turns with a bare asyncio.create_task that bypassed TaosClient.run_turn inflight bounding and kept no strong reference (a turn task could be collected mid-turn): dispatch now goes through run_turn and tracks tasks until they finish.
