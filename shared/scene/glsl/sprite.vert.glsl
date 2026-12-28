// One painted rectangle (letters or a card): a_rect is left, top, width, height in pixels.

in vec2 a_corner;
in vec4 a_rect;
in float a_alpha;

out vec2 v_uv;
out float v_alpha;

uniform vec2 u_resolution;

void main() {
  vec2 at = a_rect.xy + a_corner * a_rect.zw;
  v_uv = a_corner;
  v_alpha = a_alpha;
  gl_Position = vec4(at.x / u_resolution.x * 2.0 - 1.0, 1.0 - at.y / u_resolution.y * 2.0, 0.0, 1.0);
}
