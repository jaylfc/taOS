// One square per piece, in pixels with the origin at the top left.
// a_rect is centre x, centre y, half size of the square and one spare number.

in vec2 a_corner;
in vec4 a_rect;
in vec4 a_paint;
in float a_kind;

out vec2 v_uv;
out vec3 v_colour;
out float v_light;
out vec3 v_shape;

uniform vec2 u_resolution;

void main() {
  vec2 at = a_rect.xy + (a_corner * 2.0 - 1.0) * a_rect.z;
  v_uv = a_corner;
  v_colour = a_paint.rgb;
  v_light = a_paint.a;
  v_shape = vec3(a_rect.z, a_rect.w, a_kind);
  gl_Position = vec4(at.x / u_resolution.x * 2.0 - 1.0, 1.0 - at.y / u_resolution.y * 2.0, 0.0, 1.0);
}
