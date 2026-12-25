// The painted picture, premultiplied, faded as a whole.

in vec2 v_uv;
in float v_alpha;

out vec4 fragColour;

uniform sampler2D u_picture;

void main() {
  fragColour = texture(u_picture, v_uv) * v_alpha;
}
