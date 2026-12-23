// The Classic theme's page: its own board at night under one lamp. A white king and a black knight
// stand beside the page's content, the other army waits out of focus in the dark.
#include "common.glsl"
#include "staunton.glsl"
const float BOARD = 0., WHITE = 1., BLACK = 2.;
const vec3 LAMP = vec3(-4.5, -1.5, 9.), LAMP_COLOR = vec3(1., .72, .44) * 105.;
const vec3 LAMP_AXIS = normalize(vec3(.32, .42, -1.));
const float TALLEST = 1.9;

vec2 best(vec2 a, float d, float m) { return d < a.x ? vec2(d, m) : a; }
float standing(vec3 p, float y, bool pawns) {
  p.y -= y; p.x -= clamp(floor(p.x), -7., 6.) + .5;
  return .8 * (pawns ? pawn(p / 1.3) * 1.3 : king(p / 1.65) * 1.65);
}
vec2 map(vec3 p) {
  vec2 r = vec2(p.z, BOARD);
  if (p.z > TALLEST + .3) return vec2(p.z - TALLEST, BOARD);
  r = best(r, king((p - vec3(-3.5, -.4, 0)) / 1.75) * 1.75, WHITE);
  r = best(r, pawn((p - vec3(-2.5, 1.5, 0)) / 1.35) * 1.35, WHITE);
  vec3 k = p - vec3(3.5, -.4, 0); k.xy *= rot(2.65);
  r = best(r, knight(k / 1.75) * 1.75, BLACK);
  r = best(r, pawn((p - vec3(2.5, 1.5, 0)) / 1.35) * 1.35, BLACK);
  // The far rows begin behind y = 6: until close by, a bound is enough.
  if (p.y < 4.5) return vec2(min(r.x, 6. - p.y), r.y);
  r = best(r, standing(p, 6.5, true), BLACK);
  return best(r, standing(p, 7.5, false), BLACK);
}
float march(vec3 o, vec3 d, float far, out float m) {
  float t = 0.;
  for (int i = 0; i < 200; i++) {
    vec3 p = o + d * t;
    if (t > far || (p.z > TALLEST + .4 && d.z > 0.)) return -1.;
    vec2 r = map(p);
    if (r.x < .0006 + .0002 * t) { m = r.y; return t; }
    t += r.x;
  }
  return -1.;
}
vec3 normalAt(vec3 p) {
  vec2 e = vec2(.002, -.002);
  return normalize(e.xyy * map(p + e.xyy).x + e.yyx * map(p + e.yyx).x + e.yxy * map(p + e.yxy).x + e.xxx * map(p + e.xxx).x);
}
// The room: near dark, with the lamp's shade and a cool window for the gloss on the pieces.
vec3 room(vec3 d) {
  return vec3(.045, .032, .024) * (.4 + .6 * max(d.z, 0.))
    + vec3(1.6, 1.0, .55) * smoothstep(.93, .99, dot(d, normalize(vec3(-.6, .35, .72))))
    + vec3(.10, .13, .18) * smoothstep(.80, .98, dot(d, normalize(vec3(.9, .4, .35))));
}
vec3 wood(vec2 p) {
  vec2 c = floor(p); bool dark = mod(c.x + c.y, 2.) < .5; float s = hash21(c + 40.);
  vec2 g = dark ? p : p.yx;
  float w = fbm(vec2(g.x * 1.2 + s * 30., g.y * 16. + 2. * fbm(g * vec2(.8, 2.) + s * 9., 3)), 4);
  // Around the square colors of the Classic board.
  vec3 al = dark ? mix(hex(0x6e4227), hex(0xa86f48), w) : mix(hex(0xc79f6c), hex(0xeed3a6), w);
  vec2 e = abs(fract(p) - .5);
  return al * (.85 + .3 * s) * mix(1., .35, smoothstep(.488, .498, max(e.x, e.y)));
}

vec4 render(vec2 px) {
  vec2 uv = (px - .5 * iResolution) / iResolution.y;
  vec3 o = vec3(0, -9., 3.3), at = vec3(0, .5, 1.75);
  vec3 f = normalize(at - o), rgt = normalize(cross(f, vec3(0, 0, 1))), up = cross(rgt, f);
  vec3 d = normalize(f + (rgt * uv.x + up * uv.y) * .60);
  // A wide lens, focused on the two pieces in front.
  float a = 2. * PI * rnd(), lens = .10 * sqrt(rnd()); vec3 focus = o + d * 8.8;
  o += (rgt * cos(a) + up * sin(a)) * lens; d = normalize(focus - o);
  vec3 sum = vec3(0), thr = vec3(1);
  for (int b = 0; b < 5; b++) {
    float m; float t = march(o, d, 40., m);
    if (t < 0.) { sum += b > 0 ? thr * room(d) : vec3(.020, .013, .009) * (1. + 1.5 * exp(-6. * abs(uv.y - .1))); break; }
    vec3 p = o + d * t, n, al; float gloss = .05, blur = .04;
    if (m == BOARD) { n = vec3(0, 0, 1); al = wood(p.xy); blur = .07; }
    else {
      n = normalAt(p); float v = fbm(p * vec3(9., 9., 2.), 3);
      al = m == WHITE ? mix(hex(0xd9c6a2), hex(0xf3e6c8), v) : mix(hex(0x1b1310), hex(0x3a2820), v);
    }
    vec3 q = p + n * .006;
    if (rnd() < gloss + .8 * pow(1. - max(dot(-d, n), 0.), 5.)) { o = q; d = normalize(reflect(d, n) + blur * cosineDir(n)); continue; }
    vec3 L = LAMP + (vec3(rnd(), rnd(), rnd()) - .5) * 1.4 - q; float r2 = dot(L, L); L /= sqrt(r2);
    float m2, pool = .10 + .9 * smoothstep(.72, .97, dot(-L, LAMP_AXIS));
    if (dot(n, L) > 0. && march(q, L, 30., m2) < 0.) sum += thr * al * LAMP_COLOR * dot(n, L) / r2 * pool;
    thr *= al; o = q; d = cosineDir(n);
  }
  return vec4(min(sum, vec3(1.6)), 1);
}
