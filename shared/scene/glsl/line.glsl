// A smooth thin line, 0 outside its width.

in vec3 v_colour;
in float v_light;
in float v_across;
in float v_half;

out vec4 fragColour;

void main() {
  float cover = clamp(v_half + 0.5 - abs(v_across), 0.0, 1.0);
  float alpha = cover * v_light;
  fragColour = vec4(v_colour * alpha, alpha);
}
