// The whole picture, from two triangles.

in vec2 a_corner;

void main() {
  gl_Position = vec4(a_corner * 2.0 - 1.0, 0.0, 1.0);
}
