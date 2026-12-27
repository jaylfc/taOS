// One orb and its rays, or the heart of the ball (kind below 0), as plain light into a small picture with room above
// 1. It ends at exactly 0 inside its square. beamsout.glsl turns the sum into what is seen.
// v_shape: half the square in pixels, phase (0 to 1000), kind. The phase only turns whole circles until 1000.

in vec2 v_uv;
in vec3 v_colour;
in float v_light;
in vec3 v_shape;

out vec4 fragColour;

float hash(float p) {
  p = fract(p * 0.1031);
  p *= p + 33.33;
  p *= p + p;
  return fract(p);
}

// Soft noise round a circle of "round" steps: no seam where it closes.
float noise(float x, float seed, float round) {
  float i = floor(x);
  float f = fract(x);
  f = f * f * (3.0 - 2.0 * f);
  return mix(hash(mod(i, round) + seed), hash(mod(i + 1.0, round) + seed), f);
}

void main() {
  vec2 p = v_uv * 2.0 - 1.0;
  float part = length(p);
  if (part >= 1.0) {
    fragColour = vec4(0.0);
    return;
  }
  float v = v_light;
  float turn = v_shape.y;
  float a = atan(-p.y, p.x) / 6.2831853 + 0.5;
  float edge = 1.0 - smoothstep(0.7, 1.0, part);
  vec3 light;
  if (v_shape.z >= 0.0) {
    // In sizes of the orb.
    float far = (3.0 + 17.0 * v) * 2.3;
    float d = part * far;
    float seed = v_shape.z;
    float ray = 0.0;
    float fall = exp(-5.29 * part) * smoothstep(0.55, 1.9, d);
    if (fall > 0.004) {
      float wide = noise(fract(a + turn * 0.006) * 13.0, seed, 13.0) * noise(fract(a - turn * 0.009) * 31.0, seed + 40.0, 31.0);
      float fine = noise(fract(a + turn * 0.004) * 71.0, seed + 90.0, 71.0);
      ray = smoothstep(0.34 - 0.13 * v, 0.80 - 0.16 * v, wide) * (0.45 + 0.75 * fine);
    }
    light = v_colour * (ray * fall * (0.10 + 0.75 * v) + exp(-d * d / 1.1) * (0.16 + 0.40 * v));
    float white = max(v_colour.r, max(v_colour.g, v_colour.b));
    light += mix(v_colour, vec3(white), 0.55) * exp(-d * d * 10.0) * (0.35 + 0.6 * v);
  } else {
    // In short sides of the screen.
    float d = part * 5.0 / (4.6 - 2.9 * v);
    vec3 colour = mix(vec3(0.45, 0.66, 0.95), vec3(1.0, 0.80, 0.56), smoothstep(0.25, 0.95, v)) * v_colour;
    float pulse = 0.9 + 0.1 * sin(turn * 6.2831853 * 0.215);
    // Tokens run outwards along the beams as small steps of light.
    float run = 0.80 + 0.45 * pow(0.5 + 0.5 * sin(d * 26.0 - turn * 6.2831853 * 0.477), 6.0) * v;
    float fine = noise(fract(a + turn * 0.005) * 29.0, 501.0, 29.0) * noise(fract(a - turn * 0.007) * 67.0, 541.0, 67.0);
    fine = smoothstep(0.36 - 0.12 * v, 0.78 - 0.14 * v, fine) * (0.5 + 0.7 * noise(fract(a + turn * 0.003) * 140.0, 601.0, 140.0));
    light = colour * fine * run * exp(-5.0 * part) * smoothstep(0.02, 0.13, d) * (0.08 + 0.62 * v);
    light += colour * exp(-d * d / (0.0022 + 0.0050 * v)) * (0.16 + 0.34 * v) * pulse;
    light += mix(colour, v_colour, 0.5) * exp(-d * d / 0.00035) * (0.4 + 0.5 * v);
  }
  fragColour = vec4(light * edge, 0.0);
}
