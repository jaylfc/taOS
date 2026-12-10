# Shape panel protocol (E0-5 spike)

The panel and the scene runtime exchange JSON messages over a local
WebSocket (default `ws://127.0.0.1:9876`). The panel is the controller;
the runtime is the source of truth for the live scene.

## Messages (panel -> runtime)

- `{"op":"list"}`  
  Request the scene outline.
- `{"op":"select","id":"box-1"}`  
  Select a shape (runtime may highlight it).
- `{"op":"set","id":"box-1","prop":"position.x","value":1.5}`  
  Set one property. `value` is a number or string (color).
- `{"op":"set","id":"box-1","prop":"color","value":"#ff0000"}`

## Messages (runtime -> panel)

- `{"op":"scene","shapes":[...]}`  
  Full scene outline plus property values (sent on connect and after
  any accepted change).
- `{"op":"selected","id":"box-1"}`  
  Confirms selection.
- `{"op":"error","message":"..."}`

## Property paths

`name`, `position.x|y|z`, `rotation.x|y|z`, `scale.x|y|z`, `color`.

The protocol is intentionally tiny so the same QML panel can drive
either runtime without a per-engine data model.
