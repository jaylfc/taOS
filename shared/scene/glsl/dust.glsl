#version 300 es
// One source for WebGL2 and for Qt's GLSL ES compiler. Dust drifts with time.
precision highp float;

out vec4 fragColour;

uniform float u_time;
uniform vec2 u_resolution;
uniform float u_seed;
uniform float u_brightness;

float hash(vec2 p) {
  vec3 p3 = fract(vec3(p.xyx) * 0.1031);
  p3 += dot(p3, p3.yzx + 33.33);
  return fract((p3.x + p3.y) * p3.z);
}

void main() {
  vec2 uv = gl_FragCoord.xy / u_resolution;
  float aspect = u_resolution.x / max(u_resolution.y, 1.0);
  vec2 p = vec2(uv.x * aspect, uv.y);
  p.x += u_time * 0.012 + u_seed * 0.001;
  p.y += sin(u_time * 0.07 + u_seed) * 0.015;
  vec2 cell = floor(p * 70.0);
  vec2 f = fract(p * 70.0);
  float n = hash(cell + u_seed);
  vec2 mote = vec2(hash(cell + 1.7), hash(cell + 9.2));
  mote = fract(mote + vec2(u_time * (0.015 + n * 0.02), u_time * 0.011));
  float speck = smoothstep(0.055, 0.0, length(f - mote)) * (0.3 + 0.7 * n);
  float alpha = speck * 0.32 * u_brightness;
  fragColour = vec4(vec3(0.62, 0.64, 0.70) * alpha, alpha);
}
