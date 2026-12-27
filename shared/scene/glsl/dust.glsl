// Dust drifts for one hour, then the same picture starts again.
// A speck fades out before it leaves its cell. The field moves 3024 cells an
// hour, and the pattern repeats after as many cells, so the hour has no seam.

out vec4 fragColour;

uniform vec2 u_resolution;
uniform float u_time;
uniform float u_seed;
uniform float u_brightness;
// Share of the cells left empty: 0 is a speck in every cell.
uniform float u_sparse;

float hash(vec2 p) {
  p.x = mod(p.x, 3024.0);
  vec3 p3 = fract(vec3(p.xyx) * 0.1031);
  p3 += dot(p3, p3.yzx + 33.33);
  return fract((p3.x + p3.y) * p3.z);
}

void main() {
  vec2 uv = gl_FragCoord.xy / u_resolution;
  float aspect = u_resolution.x / max(u_resolution.y, 1.0);
  vec2 p = vec2(uv.x * aspect, uv.y);
  float wrap = u_time / 3600.0;
  p.y += sin(wrap * 6.28318530718 * 40.0 + u_seed) * 0.015;
  vec2 grid = p * 70.0;
  float shift = wrap * 3024.0;
  float shiftCell = floor(shift);
  float shiftFrac = shift - shiftCell;
  vec2 cell = floor(grid);
  vec2 f = fract(grid);
  cell.x += shiftCell;
  f.x += shiftFrac;
  if (f.x >= 1.0) {
    f.x -= 1.0;
    cell.x += 1.0;
  }
  // Back to 0 to 3023 before anything is added, so a speck keeps its place
  // and its light when the hour starts again.
  cell.x = mod(cell.x, 3024.0);
  // Nearly every cell is empty: say so first, before the rest is worked out.
  if (hash(cell + 3.1) < u_sparse) {
    fragColour = vec4(0.0);
    return;
  }
  float n = hash(cell + u_seed);
  float band = floor(n * 8.0);
  vec2 mote = vec2(hash(cell + 1.7), hash(cell + 9.2));
  mote = fract(mote + vec2(54.0 + band * 8.0, 40.0) * wrap);
  float edge = min(min(mote.x, 1.0 - mote.x), min(mote.y, 1.0 - mote.y));
  float fade = smoothstep(0.055, 0.11, edge);
  float speck = (1.0 - smoothstep(0.0, 0.055, length(f - mote))) * (0.3 + 0.7 * n) * fade;
  float alpha = speck * 0.32 * u_brightness;
  fragColour = vec4(vec3(0.62, 0.64, 0.70) * alpha, alpha);
}
