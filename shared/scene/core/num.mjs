// Whole-number helpers for the scene. ES2016 only: time and the seed come in as arguments.

function mul32(a, b) {
  var aLo = a & 65535;
  var aHi = a >>> 16;
  var bLo = b & 65535;
  var bHi = b >>> 16;
  return ((aLo * bLo) + (((aHi * bLo + aLo * bHi) & 65535) << 16)) >>> 0;
}

function hashOf(text, seed) {
  var h = 2166136261;
  var s = String(seed) + ":" + String(text);
  var i;
  for (i = 0; i < s.length; i++) {
    h = mul32(h ^ s.charCodeAt(i), 16777619);
  }
  return h >>> 0;
}

// The same few names are asked for many times per picture, and Qt's engine is
// slow at this sum: remember the answers.
var known = {};
var knownCount = 0;

function hash(text, seed) {
  var key = String(seed) + "|" + String(text);
  var found = known[key];
  if (found !== undefined) return found;
  if (knownCount >= 2000) {
    known = {};
    knownCount = 0;
  }
  found = hashOf(text, seed);
  known[key] = found;
  knownCount += 1;
  return found;
}

function clamp(value, lo, hi) {
  if (value < lo) return lo;
  if (value > hi) return hi;
  return value;
}

function lerp(a, b, t) {
  return a + (b - a) * t;
}

function hypot(dx, dy) {
  return Math.sqrt(dx * dx + dy * dy);
}

function round6(value) {
  var n = Math.round(value * 1000000) / 1000000;
  if (n === 0) return 0;
  return n;
}

function shaderTime(time) {
  var t = time % 3600;
  if (t < 0) t += 3600;
  return t;
}

function controllerTime(localNow, sample) {
  return sample.server + (localNow - sample.local);
}

export { hash, clamp, lerp, hypot, round6, shaderTime, controllerTime };
