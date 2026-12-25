// A soft disc for one piece. The light comes from the piece. It ends at exactly 0
// inside the square: the screen stays black around it, so an OLED panel stays dark.

in vec2 v_uv;
in vec3 v_colour;
in float v_light;

out vec4 fragColour;

void main() {
  vec2 p = v_uv * 2.0 - 1.0;
  float r = length(p);
  float core = exp(-r * r * 6.0);
  float halo = exp(-r * r * 1.35) * 0.42;
  float edge = 1.0 - smoothstep(0.55, 1.0, r);
  float glow = (core + halo) * edge * v_light;
  fragColour = vec4(v_colour * glow, glow);
}
