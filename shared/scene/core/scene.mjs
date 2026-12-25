// Public entry. Qt loads this file as a module, as it is.
// A picture with 20 agents and 10 comets took 1.1 ms.

export { pieces, PLAY_AFTER, COMET_SECONDS, CARD_SECONDS } from "./pieces.mjs";
export { turnAngle } from "./layout.mjs";
export { route } from "./route.mjs";
export { shaderTime, controllerTime } from "./num.mjs";
