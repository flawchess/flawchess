// The boards of the Zen Garden's veranda, along the page's lower edge: the basin and the writing table
// stand on them. x is not in perspective, so the picture can be repeated sideways. Behind the last
// board it is empty: there the garden begins.
#include "common.glsl"

const float BOARD = .62, FAR = 1.12;
const vec3 LIGHT = vec3(1., .84, .64) * 1.86 + vec3(.95, .98, .97);

vec4 render(vec2 px) {
  // The camera of zen_writing.glsl, without its turn to the side.
  vec3 at = vec3(0, -.10, .62), o = at + vec3(0, -7.45, 4.9), f = normalize(at - o), up = cross(vec3(1, 0, 0), f);
  vec3 d = normalize(f * 9. + up * (px.y - 275.) / 960. * 4.7);
  float y = o.y - d.y * o.z / d.z, u = px.x / iResolution.x;
  if (y > FAR) return vec4(0);
  float i = floor((FAR - y) / BOARD), v = fract((FAR - y) / BOARD), h = hash1(i * 7.3 + 2.);
  // The grain: rings that wander, long fibres and fine streaks.
  float wander = texture(iTex0, vec2(u + h, v * .06 + h)).r - .5;
  float ring = .5 + .5 * sin((v * 6. + wander * 4.5 + h * 9.) * 2. * PI);
  float fib = texture(iTex0, vec2(u + h, v * 2.7 + h)).b, fine = texture(iTex0, vec2(u * 2. + h, v * 5.3)).a, streak = 0.;
  for (int k = 0; k < 12; k++) streak += texture(iTex0, vec2(u + h + float(k) * .004, v * 1.9 + h)).a / 12.;
  vec3 al = mix(hex(0x573f30), hex(0x8f6e54), .18 * ring + .34 * fib + .5 * streak + .22 * (h - .5)) * (.86 + .20 * fine);
  al = mix(al, al.ggg * vec3(1.08, 1., .92), .22);
  // Rounded edges with a dark gap between them; the outer edge catches the light.
  float e = min(v, 1. - v) * BOARD, gap = smoothstep(.004, .016, e), lit = mix(.55, 1., smoothstep(.0, .05, e));
  lit += .22 * smoothstep(.05, .02, v * BOARD) * gap;
  if (i < .5 && v * BOARD < .05) { gap = 1.; lit = 1.25; }
  return vec4(al * lit * mix(.10, 1., gap) * LIGHT, 1);
}
