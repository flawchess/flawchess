// The Classic theme's page: its own board at night under one lamp. A white king and a black knight
// stand beside the page's content, the other army waits out of focus in the dark. Behind it all, a
// dim study: on each side a tall window over a city at night, blurred to soft discs of light.
#include "common.glsl"
#include "staunton.glsl"
const float BOARD = 0., WHITE = 1., BLACK = 2.;
const vec3 LAMP = vec3(-4.5, -1.5, 9.), LAMP_COLOR = vec3(1., .72, .44) * 105.;
const vec3 LAMP_AXIS = normalize(vec3(.32, .42, -1.));
const float TALLEST = 1.9;
const float WALL_Y = 22., WINDOW_X = 11.6, WINDOW_HALF = 2.7;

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
    + vec3(.12, .23, .46) * 1.5 * smoothstep(.80, .97, dot(d, normalize(vec3(d.x < 0. ? -.55 : .55, .8, .22))));
}
// One layer of city lights: soft discs on a loose grid, mostly warm. q in cells.
vec3 lights(vec2 q, float share, float radius) {
  vec3 sum = vec3(0);
  for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++) {
    vec2 c = floor(q) + vec2(x, y); float h = hash21(c + 17.); if (h > share) continue;
    float r = radius * (.7 + .5 * hash21(c + 5.)), d = length(q - c - .25 - .5 * hash22(c + 3.));
    vec3 tint = h < share * .62 ? vec3(1., .56, .20) : h < share * .84 ? vec3(1., .80, .52) : h < share * .94 ? vec3(.42, .72, 1.) : vec3(1., .22, .10);
    sum += tint * (.35 + .65 * hash21(c + 29.)) * smoothstep(r, r * .82, d) * (.72 + .28 * smoothstep(r * .5, r, d));
  }
  return sum;
}
// The far wall of the study. The lens blurs it a little; the discs are drawn as large as a wider one would make them.
vec3 study(vec3 o, vec3 d) {
  vec3 p = o + d * ((WALL_Y - o.y) / d.y); float side = sign(p.x), x = abs(p.x) - WINDOW_X;
  vec3 c = vec3(.0125, .0080, .0056) * (.7 + .5 * smoothstep(9., 1., p.z));
  // Bookshelves between the windows, just a rhythm of warm and dark.
  float book = hash1(floor(p.x * 2.6) + 31. * floor(p.z / 1.5)); c *= mix(1., .55 + .9 * book, smoothstep(.15, .5, abs(fract(p.z / 1.5) - .5) * 2.) * .6);
  float in_ = smoothstep(.10, -.10, max(abs(x) - WINDOW_HALF, .7 - p.z));
  if (in_ > 0.) {
    vec3 sky = mix(vec3(.022, .040, .092), vec3(.007, .020, .062), smoothstep(1.5, 7.5, p.z)); sky += vec3(.070, .026, .008) * exp(-max(p.z - 1.4, 0.) * 1.3);
    // Towers, and the lights in and before them.
    float t = floor(p.x * 1.1), roof = 2.3 + 2.6 * hash1(t + 3.) * step(.3, hash1(t + 8.));
    sky = mix(sky, vec3(.006, .010, .022), .85 * smoothstep(.12, -.12, p.z - roof));
    float low = smoothstep(4.6, 1.6, p.z + .6 * sin(p.x * 2.));
    sky += lights(vec2(p.x * 1.75, p.z * 1.75) + 9., .52 * low, .40) * .50 + lights(vec2(p.x * .95 + 4., p.z * .95), .46 * smoothstep(3.9, 1.4, p.z), .40) * .62;
    sky += vec3(.62, .72, .95) * .55 * smoothstep(.62, .52, length(vec2(p.x - 12.6, p.z - 3.95)));  // the moon
    float bar = min(abs(abs(x) - .0), min(abs(p.z - 3.3), abs(p.z - 5.9))); sky *= mix(.16, 1., smoothstep(.05, .22, bar));
    c = mix(c, sky, in_);
  }
  // Curtains, with a little of the lamp on their folds.
  float cx = abs(x) - WINDOW_HALF - .55; float fold = .5 + .5 * sin(p.x * 9. + sin(p.z * .7));
  c = mix(c, vec3(.060, .016, .012) * (.25 + .75 * fold * fold) * smoothstep(-1., 7., p.z + 3.), smoothstep(.62, .45, abs(cx)));
  return c;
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
  vec3 sum = vec3(0), thr = vec3(1); bool mirror = true;  // the varnish mirrors the study; everything else sees a plain dim room
  for (int b = 0; b < 5; b++) {
    float m; float t = march(o, d, 40., m);
    if (t < 0.) { sum += thr * (mirror && d.y > .3 ? study(o, d) + (b > 0 ? vec3(.10, .055, .022) * smoothstep(.93, .99, dot(d, normalize(vec3(-.6, .35, .72)))) : vec3(0)) : room(d)); break; }
    vec3 p = o + d * t, n, al; float gloss = .05, blur = .04;
    if (m == BOARD) { n = vec3(0, 0, 1); al = wood(p.xy); blur = .07; }
    else {
      n = normalAt(p); float v = fbm(p * vec3(9., 9., 2.), 3);
      al = m == WHITE ? mix(hex(0xd9c6a2), hex(0xf3e6c8), v) : mix(hex(0x1b1310), hex(0x3a2820), v);
    }
    vec3 q = p + n * .006;
    if (rnd() < gloss + .8 * pow(1. - clamp(dot(-d, n), 0., 1.), 5.)) { o = q; d = normalize(reflect(d, n) + blur * cosineDir(n)); mirror = m == BOARD; continue; }
    vec3 L = LAMP + (vec3(rnd(), rnd(), rnd()) - .5) * 1.4 - q; float r2 = dot(L, L); L /= sqrt(r2);
    float m2, pool = .10 + .9 * smoothstep(.72, .97, dot(-L, LAMP_AXIS));
    if (dot(n, L) > 0. && march(q, L, 30., m2) < 0.) sum += thr * al * LAMP_COLOR * dot(n, L) / r2 * pool;
    thr *= al; o = q; d = cosineDir(n); mirror = false;
  }
  return vec4(min(sum, vec3(1.6)), 1);
}
