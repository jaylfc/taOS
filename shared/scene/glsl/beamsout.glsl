// The sum of all beams onto the picture: soft at the top, exactly black at the bottom, dark behind the clock, and a
// grain of less than one step of grey, so that a wide faint ray has no bands.

out vec4 fragColour;

uniform vec2 u_resolution;
uniform vec2 u_pad;
// The clock: middle and half size in parts of the picture, from the top left; nothing to keep clear when it is 0.
uniform vec4 u_clock;
uniform sampler2D u_picture;

float hash(vec2 p) {
  vec3 p3 = fract(vec3(p.xyx) * 0.1031);
  p3 += dot(p3, p3.yzx + 33.33);
  return fract((p3.x + p3.y) * p3.z);
}

void main() {
  vec3 c = texture(u_picture, gl_FragCoord.xy / u_resolution).rgb;
  float most = max(c.r, max(c.g, c.b));
  if (most < 0.0139) {
    fragColour = vec4(0.0);
    return;
  }
  c = max(1.0 - exp(-c * 1.15) - 0.016, 0.0);
  if (u_clock.z > 0.0) {
    vec2 at = vec2(gl_FragCoord.x / u_resolution.x, 1.0 - gl_FragCoord.y / u_resolution.y);
    vec2 q = (at - u_clock.xy) / u_clock.zw;
    c *= 1.0 - 0.85 * exp(-dot(q, q));
  }
  c = max(c + step(0.002, c) * (hash(gl_FragCoord.xy) - 0.5) / 255.0, 0.0);
  fragColour = vec4(c, max(c.r, max(c.g, c.b)));
}
