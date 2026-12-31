#version 440
layout(location = 0) in vec2 at;
layout(location = 0) out vec4 color;
layout(std140, binding = 0) uniform buf { mat4 matrix; float opacity; float nv12; float full; };
layout(binding = 1) uniform sampler2D py;
layout(binding = 2) uniform sampler2D pu;
layout(binding = 3) uniform sampler2D pv;
void main() {
    float y = texture(py, at).r;
    vec2 c = mix(vec2(texture(pu, at).r, texture(pv, at).r), texture(pu, at).rg, nv12) - 0.50196;
    y = mix((y - 0.062745) * 1.164384, y, full);
    c *= mix(1.138393, 1.0, full);
    vec3 rgb = vec3(y + 1.5748 * c.y, y - 0.187324 * c.x - 0.468124 * c.y, y + 1.8556 * c.x);  // BT.709
    color = vec4(clamp(rgb, 0.0, 1.0), 1.0) * opacity;
}
