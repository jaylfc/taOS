#version 300 es
// One source for WebGL2 and for Qt's GLSL ES compiler. A soft disc for a piece.
precision highp float;

in vec2 v_uv;
in vec3 v_colour;
in float v_light;

out vec4 fragColour;

uniform float u_time;

void main() {
  vec2 p = v_uv * 2.0 - 1.0;
  float r = length(p);
  float core = exp(-r * r * 6.0);
  float halo = exp(-r * r * 1.35) * 0.42;
  float pulse = 0.86 + 0.14 * sin(u_time * 1.3);
  float glow = (core + halo) * v_light * pulse;
  fragColour = vec4(v_colour * glow, glow);
}
