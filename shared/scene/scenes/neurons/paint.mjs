// Draw lists. Three flat arrays a host hands to the graphics chip as they are:
//   glow  x, y, half, spare, r, g, b, light, kind      (soft, ends at 0 at "half")
//   shape x, y, half, ring width, r, g, b, light, kind (kind 0 ball, 1 ring)
//   line  x0, y0, x1, y1, w0, w1, a0, a1, r, g, b

var known = {};

function rgb(hex) {
  var found = known[hex];
  if (found) return found;
  found = [
    parseInt(hex.slice(1, 3), 16) / 255,
    parseInt(hex.slice(3, 5), 16) / 255,
    parseInt(hex.slice(5, 7), 16) / 255
  ];
  known[hex] = found;
  return found;
}

function lists() {
  return { glow: [], shape: [], line: [] };
}

function glow(out, x, y, half, colour, light) {
  if (light <= 0.004 || half <= 0) return;
  var c = rgb(colour);
  out.glow.push(x, y, half, 0, c[0], c[1], c[2], light, 0);
}

function disc(out, x, y, radius, colour, light) {
  if (light <= 0.004 || radius <= 0) return;
  var c = rgb(colour);
  out.shape.push(x, y, radius + 1, 0, c[0], c[1], c[2], light, 0);
}

function ring(out, x, y, radius, width, colour, light) {
  if (light <= 0.004 || radius <= 0) return;
  var c = rgb(colour);
  out.shape.push(x, y, radius + 1, width, c[0], c[1], c[2], light, 1);
}

function line(out, x0, y0, x1, y1, w0, w1, a0, a1, colour) {
  if (a0 <= 0.004 && a1 <= 0.004) return;
  var c = rgb(colour);
  out.line.push(x0, y0, x1, y1, w0, w1, a0, a1, c[0], c[1], c[2]);
}

export { rgb, lists, glow, disc, ring, line };
