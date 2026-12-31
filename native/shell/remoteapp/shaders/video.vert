#version 440
layout(location = 0) in vec4 pos;
layout(location = 1) in vec2 uv;
layout(location = 0) out vec2 at;
layout(std140, binding = 0) uniform buf { mat4 matrix; float opacity; float nv12; float full; };
void main() { at = uv; gl_Position = matrix * pos; }
