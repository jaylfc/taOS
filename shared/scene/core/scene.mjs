// Public entry. Qt loads this file as a module, as it is.
// A picture with 20 agents takes about 3.5 ms in Qt
// with two comets and about 8 ms with ten.

export { pieces, PLAY_AFTER, COMET_SECONDS, CARD_SECONDS } from "./pieces.mjs";
export { turnAngle } from "./layout.mjs";
export { route } from "./route.mjs";
export { shaderTime, controllerTime } from "./num.mjs";
