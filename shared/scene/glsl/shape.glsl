// A crisp round shape: kind 0 is a lit ball, kind 1 a ring of the given width.
// The square is one pixel larger than the shape, so the soft edge fits and ends at 0.

in vec2 v_uv;
in vec3 v_colour;
in float v_light;
in vec3 v_shape;

out vec4 fragColour;

void main() {
  vec2 p = (v_uv * 2.0 - 1.0) * v_shape.x;
  float radius = v_shape.x - 1.0;
  float d = length(p);
  float cover;
  vec3 colour = v_colour;
  if (v_shape.z > 0.5) {
    cover = clamp(v_shape.y * 0.5 + 0.5 - abs(d - (radius - v_shape.y * 0.5)), 0.0, 1.0);
  } else {
    cover = clamp(radius + 0.5 - d, 0.0, 1.0);
    vec2 lit = (p - vec2(-0.32, 0.36) * radius) / max(radius, 1.0);
    colour = mix(colour * (1.0 - 0.45 * smoothstep(0.35, 1.0, d / max(radius, 1.0))),
                 vec3(1.0), exp(-dot(lit, lit) * 9.0) * 0.85);
  }
  float alpha = cover * v_light;
  fragColour = vec4(colour * alpha, alpha);
}
