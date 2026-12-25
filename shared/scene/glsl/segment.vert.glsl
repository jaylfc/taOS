// One thin strip per line. a_ends is x0 y0 x1 y1 in pixels, a_widths the width and light at each end.

in vec2 a_corner;
in vec4 a_ends;
in vec4 a_widths;
in vec3 a_colour;

out vec3 v_colour;
out float v_light;
out float v_across;
out float v_half;

uniform vec2 u_resolution;

void main() {
  vec2 from = a_ends.xy;
  vec2 to = a_ends.zw;
  vec2 along = to - from;
  float len = length(along);
  vec2 dir = len > 0.001 ? along / len : vec2(1.0, 0.0);
  vec2 side = vec2(-dir.y, dir.x);
  float width = mix(a_widths.x, a_widths.y, a_corner.x);
  float reach = width * 0.5 + 1.0;
  float across = a_corner.y * 2.0 - 1.0;
  vec2 at = mix(from, to, a_corner.x) + side * across * reach;
  v_colour = a_colour;
  v_light = mix(a_widths.z, a_widths.w, a_corner.x);
  v_across = across * reach;
  v_half = width * 0.5;
  gl_Position = vec4(at.x / u_resolution.x * 2.0 - 1.0, 1.0 - at.y / u_resolution.y * 2.0, 0.0, 1.0);
}
