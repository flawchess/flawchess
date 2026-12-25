// The Classic theme's page: a workshop where broken chess pieces are mended with gold, the way Japanese
// potters mend a bowl. A white king and a black knight stand beside the page's content, whole again. The
// board they stand on is unbroken. A pawn is still in two parts beside a bowl of gold. Out of focus
// behind them: a lathe with a half-turned king, blocks and tools on the bench, finished sets on a shelf,
// late sun from the left, one lamp.
#include "common.glsl"
#include "staunton.glsl"
const float BOARD = 0., WHITE = 1., BLACK = 2., BENCH = 3., WALL = 4., SHELF = 5., RAW = 6., SET_WHITE = 7., SET_BLACK = 8.,
  STEEL = 9., HANDLE = 10., BRASS = 11., IRON = 12., GLAZE = 13., GOLD = 14., BULB = 15.;
const vec3 KEY = vec3(-6.5, -7., 8.5), KEY_COLOR = vec3(1., .80, .58) * 74.;
const vec3 LAMP = vec3(6.35, 7.9, 4.25), LAMP_COLOR = vec3(1., .49, .21);
const vec3 SUN = normalize(vec3(-1., -.25, .34)), SUN_COLOR = vec3(1., .49, .23) * 1.45;
const float SQUARE = 1.5, BOARD_END = 7.05, BENCH_Z = -.45, WALL_Y = 14., WINDOW_X = -15.;
#ifdef HERO
// Small screens: the scene is seen from higher up and further back. The king and the knight stand close
// together, with room for the homepage's logo between them, and the board runs on below, under the text.
// index.css lays the picture out around the logo: move the camera, and those numbers have to follow.
const vec3 KING_AT = vec3(-1.86, -.5, 0), KNIGHT_AT = vec3(1.86, -.5, 0);
const vec3 PAWN_AT = vec3(3.95, -.6, 0), HEAD_AT = vec3(4.75, -1.3, .245), DISH_AT = vec3(-4.2, -1.0, 0);
const vec3 EYE = vec3(0, -12., 3.);
const float ZOOM = 1., LENS = .125, FOCUS = 11.6, HORIZON = .379;
#else
const vec3 KING_AT = vec3(-3.36, -.5, 0), KNIGHT_AT = vec3(3.40, -.5, 0);
const vec3 PAWN_AT = vec3(1.10, -.75, 0), HEAD_AT = vec3(1.88, -1.50, .245), DISH_AT = vec3(-2.02, -1.50, 0);
#endif

vec2 best(vec2 a, float d, float m) { return d < a.x ? vec2(d, m) : a; }
// Where the pawn broke: a crooked plane through its neck.
float broken(vec3 p) { return p.z - .315 - .25 * p.x - .016 * (noise(p.xy * vec2(60., 14.)) - .5) - .05 * (noise(p.xy * 8. + 4.) - .5); }
// Every piece in the picture is a candidate, but only the one whose bounding cylinder is nearest is worked
// out: drivers refuse a shader with thirty pieces in it.
const float KING = 0., QUEEN = 1., BISHOP = 2., ROOK = 3., PAWN = 4., KNIGHT = 5., STUMP = 6., HEAD = 7.;
struct Pick { float bound, others, scale, kind, m; vec3 q; };
void put(inout Pick c, vec3 q, float scale, float kind, float m) {
  float half_ = kind == KING ? .53 : kind == QUEEN ? .47 : kind == BISHOP ? .41 : kind == ROOK ? .33 : kind == PAWN ? .29 : kind == KNIGHT ? .43 : .29;
  float b = sdRod(vec2(length(q.xy), q.z - half_ * scale), (kind == KNIGHT ? .30 : .235) * scale, half_ * scale, .0);
  if (b < c.bound) c = Pick(b, min(c.others, c.bound), scale, kind, m, q); else c.others = min(c.others, b);
}
vec2 piece(Pick c) {
  if (c.bound > .25) return vec2(c.bound, c.m);
  vec3 p = c.q / c.scale; float d, m = c.m, k = c.kind;
  if (k == KING) d = king(p); else if (k == QUEEN) d = queen(p); else if (k == BISHOP) d = bishop(p); else if (k == ROOK) d = rook(p); else if (k == KNIGHT) d = knight(p);
  else {
    d = pawn(p);
    if (k != PAWN) { float side = broken(p) * (k == STUMP ? .7 : -.7); if (side > d) { d = side; m = k == STUMP ? GOLD : RAW; } }
  }
  return vec2(min(d * c.scale, c.others + .06), m);
}
vec3 turnZ(vec3 p, float a) { p.xy *= rot(a); return p; }
void onBoard(vec3 p, inout Pick c) {
  if (p.y > 8.) return;
  put(c, p - KING_AT, 2.72, KING, WHITE);
  put(c, turnZ(p - KNIGHT_AT, 2.72), 3.0, KNIGHT, BLACK);
  put(c, p - PAWN_AT, 2.5, STUMP, WHITE);
  vec3 k = turnZ(p - HEAD_AT, .6); k.xz *= rot(-1.72); put(c, k + vec3(0, 0, .455 * 2.5), 2.5, HEAD, WHITE);
  put(c, p - vec3(-4.9, 4.2, 0), 2.6, ROOK, WHITE);
  put(c, p - vec3(-2.7, 3.4, 0), 2.5, PAWN, WHITE);
  put(c, p - vec3(-1.0, 6.3, 0), 2.6, BISHOP, WHITE);
  put(c, p - vec3(2.7, 3.6, 0), 2.5, PAWN, BLACK);
  put(c, p - vec3(.72, 5.9, 0), 2.6, ROOK, BLACK);
}
// A dish of gold, and the brush across it.
vec2 dish(vec3 p, vec2 r) {
  vec3 k = p - DISH_AT; float bound = length(k - vec3(.2, .1, .5)) - .95; if (bound > .3) return best(r, bound, GLAZE);
  float l = length(k.xy), ball = length(k - vec3(0, 0, .50)), bowl = max(abs(ball - .47) - .020, k.z - .36);
  bowl = min(bowl, max(abs(l - .20) - .025, abs(k.z - .035) - .035));
  r = best(r, bowl * .9, GLAZE);
  r = best(r, max(ball - .455, k.z - .24), GOLD);
  vec3 a = vec3(-.10, -.05, .20), b = vec3(.78, .34, 1.28), q = k - a, e = b - a; float s = clamp(dot(q, e) / dot(e, e), 0., 1.);
  return best(r, length(q - e * s) - mix(.036, .024, s), s < .30 ? BRASS : HANDLE);
}
float kindOf(float i, float row) { return floor(hash1(i * 3.1 + row * 17.) * 6.); }
vec2 workshop(vec3 p, vec2 r, inout Pick far) {
  float bound = 7.7 - p.y; if (bound > .3) return best(r, bound, BENCH);
  r = best(r, WALL_Y - p.y, WALL);
  // The shelves.
  float side = p.x < 0. ? -1. : 1.; vec3 q = vec3(abs(p.x) - 9.2, p.y - 13.2, p.z);
  r = best(r, sdBox(q - vec3(0, 0, 1.51), vec3(4.7, .8, .09), .02), SHELF);
  if (side < 0.) r = best(r, sdBox(q - vec3(0, 0, 4.04), vec3(4.7, .8, .09), .02), SHELF);
  float row = side < 0. ? step(3.9, p.z) : 0., gap = 1.42, n = clamp(floor(q.x / gap), -3., 4.);
  vec3 c = vec3((q.x - (n + .5) * gap) * side, q.y + .15, q.z - 1.6 - 2.53 * row); float kind = kindOf(n + 20. * step(0., side) + 3., row);
  put(far, kind == KNIGHT ? turnZ(c, side < 0. ? .3 : 2.85) : c, 1.7, kind, row > .5 ? SET_WHITE : SET_BLACK);
  far.others = min(far.others, max(gap * .5 - abs(c.x), 0.) + .10);
  // Chisels on a rack between them.
  r = best(r, sdBox(p - vec3(0, 13.8, 5.2), vec3(3.3, .16, .12), .02), SHELF);
  float i = clamp(floor(p.x / .74), -4., 3.), l = 1.1 + .7 * hash1(i + 5.); c = vec3(p.x - (i + .5) * .74, p.y - 13.5, p.z - 5.3);
  r = best(r, sdRod(vec2(length(c.xy), c.z - .45), .12, .52, .05), HANDLE);
  r = best(r, sdBox(c + vec3(0, 0, l * .5), vec3(.07 + .05 * hash1(i + 9.), .02, l * .5), .01), STEEL);
  if (p.z > 4.2) return best(r, p.z - 3.9, RAW);
  // On the bench, left: blocks, a king still half a block, a jar of gouges.
  vec3 h = p - vec3(-6.75, 9.9, BENCH_Z); h.xy *= rot(-.25); r = best(r, sdBox(h - vec3(0, 0, 1.45), vec3(.62, .62, 1.45), .03), RAW);
  h = p - vec3(-4.95, 9.2, BENCH_Z); h.xy *= rot(.35);
  put(far, h, 2.75, KING, RAW);
  r = best(r, smax(sdBox(h - vec3(0, 0, .85), vec3(.62, .62, .85), .03), length(h - vec3(0, 0, .55)) - 1.22, .05), RAW);
  h = p - vec3(-3.0, 10.1, BENCH_Z); l = length(h.xy);
  r = best(r, max(abs(sdRod(vec2(l, h.z - .65), .46, .65, .05)) - .03, h.z - 1.25), GLAZE);
  if (length(h - vec3(0, 0, 1.4)) > 2.) r = best(r, length(h - vec3(0, 0, 1.4)) - 1.7, HANDLE);
  else for (int k = min(0, iSample); k < 5; k++) {
    float a = float(k) * 1.35 + .4; vec3 foot = vec3(.12 * cos(a), .12 * sin(a), .2), tip = vec3(.62 * cos(a), .40 * sin(a), 2.25 + .35 * hash1(a));
    r = best(r, sdSeg(h, mix(foot, tip, .55), tip, .085), HANDLE); r = best(r, sdSeg(h, foot, mix(foot, tip, .55), .03), STEEL);
  }
  // Right: the lathe. A square block is clamped on the left, the king is turned out of its other end.
  h = p - vec3(3.70, 9.9, BENCH_Z); float near = sdBox(h - vec3(0, 0, 1.6), vec3(2.9, .8, 1.9), .0); if (near > .4) return best(r, near, IRON);
  r = best(r, sdBox(vec3(h.x, abs(h.y) - .30, h.z - .95), vec3(2.8, .12, .16), .03), IRON);
  r = best(r, sdBox(vec3(abs(h.x) - 2.3, h.y, h.z - .42), vec3(.28, .52, .42), .05), IRON);
  r = best(r, smin(sdBox(h - vec3(-2.25, 0, 1.75), vec3(.52, .48, .72), .12), sdRod(vec2(length(h.yz - vec2(0, 2.15)), h.x + 1.75), .40, .20, .04), .08), IRON);
  r = best(r, sdBox(h - vec3(2.35, 0, 1.60), vec3(.26, .34, .60), .10), IRON);
  r = best(r, sdRod(vec2(length(h.yz - vec2(0, 2.15)), h.x - 2.0), .10 + .10 * clamp((h.x - 1.75) * 2., 0., 1.), .38, .02) * .8, STEEL);
  r = best(r, sdRod(vec2(length(h.yz - vec2(0, 2.15)), h.x - 2.75), .36, .07, .03), BRASS);
  h -= vec3(-1.55, 0, 2.15); vec3 t = vec3(h.y, h.z, h.x);
  r = best(r, smax(sdBox(t - vec3(0, 0, .35), vec3(.50, .50, .42), .02), length(t - vec3(0, 0, .15)) - .85, .05), RAW);
  put(far, t - vec3(0, 0, .42), 2.62, KING, RAW);
  return r;
}
vec2 lamp(vec3 p, vec2 r) {
  p -= LAMP; float bound = max(length(p.xy) - 1.0, -.4 - p.z); if (bound > .3) return best(r, bound, IRON);
  vec2 v[14] = vec2[14](vec2(0, .78), vec2(.18, .78), vec2(.24, .58), vec2(.86, .02), vec2(.83, -.01), vec2(.20, .54), vec2(0, .56), vec2(0, .6), vec2(0), vec2(0), vec2(0), vec2(0), vec2(0), vec2(0));
  r = best(r, turned(p, v, 8) - .012, IRON);
  r = best(r, max(length(p.xy) - .035, .7 - p.z), IRON);
  return best(r, length(p) - .25, BULB);
}
vec2 map(vec3 p) {
  vec2 r = vec2(max(p.z, p.y - BOARD_END), BOARD);
  r = best(r, sdBox(p - vec3(0, BOARD_END + .26, -.17), vec3(60., .26, .25), .05), SHELF);
  r = best(r, p.z - BENCH_Z, BENCH);
  Pick c = Pick(1e3, 1e3, 1., 0., WHITE, vec3(0));
  onBoard(p, c); r = lamp(p, workshop(p, dish(p, r), c));
  vec2 one = piece(c); return best(r, one.x, one.y);
}
float march(vec3 o, vec3 d, float far, out float m) {
  float t = 0.; m = -1.;
  for (int i = 0; i < 230; i++) {
    vec3 p = o + d * t;
    if (t > far || p.z > 13. || p.y < -14. || abs(p.x) > 24.) return -1.;
    vec2 r = map(p);
    if (r.x < .0005 + .00025 * t) { m = r.y; return t; }
    t += r.x;
  }
  return -1.;
}
vec3 normalAt(vec3 p) {
  // A loop that the compiler cannot unroll, so that map() is in here once and not four times.
  vec3 n = vec3(0);
  for (int i = min(0, iSample); i < 4; i++) { vec3 e = .5773 * (2. * vec3(((i + 3) >> 1) & 1, (i >> 1) & 1, i & 1) - 1.); n += e * map(p + .002 * e).x; }
  return normalize(n);
}
// Distance to the nearest seam between two shards (x), and the shard's own number (y).
vec2 shards(vec3 p) {
  vec3 i = floor(p), f = fract(p), near = vec3(0), cell = vec3(0); float d = 9.;
  for (int z = -1; z <= 1; z++) for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++) {
    vec3 g = vec3(x, y, z), r = g + .12 + .76 * hash33(i + g) - f; float e = dot(r, r);
    if (e < d) { d = e; near = r; cell = i + g; }
  }
  d = 9.;
  for (int z = -1; z <= 1; z++) for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++) {
    vec3 g = vec3(x, y, z), r = g + .12 + .76 * hash33(i + g) - f, apart = r - near;
    if (dot(apart, apart) > 1e-4) d = min(d, dot(.5 * (near + r), normalize(apart)));
  }
  return vec2(d, hash31(cell + 7.));
}
vec3 crooked(vec3 p, float much) { return p + much * (vec3(fbm(p * 2.3, 3), fbm(p * 2.3 + 40., 3), fbm(p * 2.3 + 80., 3)) - .5); }
vec2 seam(vec3 p, float m) {
  float k = m == WHITE ? 1.25 : 1.12;
  vec2 s = shards(crooked(p * k + (m == WHITE ? 2.45 : 9.3), .30)) / vec2(k, 1);
  return s;
}
// The room outside the picture: dark, with the soft key light and the windows on the left.
vec3 room(vec3 d) {
  vec3 c = vec3(.030, .021, .016) * (.35 + .65 * max(d.z, 0.));
  c += vec3(1.9, 1.45, 1.0) * smoothstep(.90, .96, dot(d, normalize(KEY)));
  return c + vec3(.34, .20, .11) * smoothstep(.55, .9, -d.x) * smoothstep(-.05, .25, d.z);
}
// A copper soft box high up behind, out of the picture: it gives the board and the pieces their warmth.
vec3 copper(vec3 d) { return vec3(1.7, .82, .34) * smoothstep(.93, .975, dot(d, normalize(vec3(5.5, 7.5, 6.)))) + vec3(.50, .30, .17) * smoothstep(.06, .0, abs(d.x + .72)) * smoothstep(-.05, .2, d.z) * smoothstep(.8, .5, d.z); }
// How much sun comes through the windows far on the left. They stand at the back: none of it reaches the board.
float pane(vec3 p) {
  vec3 q = p + SUN * ((WINDOW_X - p.x) / SUN.x); float y = mod(q.y - 5.2, 4.3), z = mod(q.z - 1.2, 3.1);
  if (y > 3.3 || q.y < 5.2 || q.z < 1.2 || q.z > 13.6) return 0.;
  return smoothstep(.055, .075, abs(y - 1.65)) * smoothstep(.42, .48, z);
}
vec3 plank(vec2 g, float s, int lo, int hi) {
  float w = fbm(vec2(g.x * .55 + s * 30., g.y * 9. + 2.4 * fbm(g * vec2(.4, 1.6) + s * 9., 3)), 5);
  return mix(hex(lo), hex(hi), w) * (.78 + .44 * hash1(s + 2.));
}
vec3 wood(vec2 p) {
  p = p / SQUARE + vec2(.5, .3);
  vec2 c = floor(p); bool dark = mod(c.x + c.y, 2.) < .5; float s = hash21(c + 40.);
  vec2 g = dark ? p : p.yx;
  float w = fbm(vec2(g.x * 1.2 + s * 30., g.y * 16. + 2. * fbm(g * vec2(.8, 2.) + s * 9., 3)), 4);
  vec3 al = dark ? mix(hex(0x33200f), hex(0x57351f), w) : mix(hex(0x8f6a42), hex(0xbd9666), w);
  vec2 e = abs(fract(p) - .5);
  return al * (.85 + .3 * s) * mix(1., .4, smoothstep(.490, .497, max(e.x, e.y)));
}

vec4 render(vec2 px) {
  vec2 uv = (px - .5 * iResolution) / iResolution.y;
#ifdef HERO
  // Looks straight ahead with the picture shifted, not tilted: the pieces stay upright.
  vec3 o = EYE, rgt = vec3(1, 0, 0), up = vec3(0, 0, 1);
  vec3 d = normalize(vec3(0, 1, 0) + (rgt * uv.x + up * (uv.y - HORIZON)) * ZOOM);
  float a = 2. * PI * rnd(), lens = LENS * sqrt(rnd()); vec3 focus = o + d * FOCUS;
#else
  vec3 o = vec3(0, -9.2, 2.15), at = vec3(0, .5, 1.78);
  vec3 f = normalize(at - o), rgt = normalize(cross(f, vec3(0, 0, 1))), up = cross(rgt, f);
  vec3 d = normalize(f + (rgt * uv.x + up * uv.y) * .60);
  float a = 2. * PI * rnd(), lens = .105 * sqrt(rnd()); vec3 focus = o + d * 9.0;
#endif
  o += (rgt * cos(a) + up * sin(a)) * lens; d = normalize(focus - o);
  vec3 sum = vec3(0), thr = vec3(1); bool mirror = true;
  for (int b = 0; b < 5; b++) {
    float m; float t = march(o, d, 60., m);
    if (b == 0) {
      // The sunbeams, seen by the dust in them.
      float far = t < 0. ? 30. : t, s = mix(min(12., far), far, rnd()), no; vec3 p = o + d * s;
      float lit = p.y > 3. ? pane(p + .75 * (vec3(rnd(), rnd(), rnd()) - .5)) : 0.;
      if (lit > 0. && march(p, SUN, 14., no) < 0.) sum += SUN_COLOR * vec3(1., .72, .62) * lit * max(far - 12., 0.) * .0060 * (.5 + fbm(p * vec3(.4, .4, .7) + 4., 3));
    }
    if (b > 0 && o.y < 6.8 && (t < 0. || m == WALL)) sum += thr * copper(d);
    if (t < 0.) { sum += thr * room(d); break; }
    // A glow low behind the board.
    if (b == 0 && m >= BENCH) sum += vec3(.040, .0175, .0070) * smoothstep(6., 13., (o + d * t).y) * exp(-max(d.z + .06, 0.) * 9.);
    if (m == BULB) { if (mirror) sum += thr * vec3(1.9, .70, .23); break; }  // orange, not white: the page's veil turns a pale bulb green
    vec3 p = o + d * t, n = normalAt(p), al; float gloss = .05, blur = .05, gold = 0.; bool metal = false;
    float v = fbm(p * vec3(7., 7., 1.6), 3);
    if (m == BOARD) { n = vec3(0, 0, 1); al = wood(p.xy); blur = .06; gloss = .06; }
    else if (m == WHITE) al = mix(hex(0xcbb48c), hex(0xf0e2c2), v);
    else if (m == BLACK) al = mix(hex(0x15100d), hex(0x32231b), v);
    else if (m == SET_WHITE) al = mix(hex(0xd9c6a2), hex(0xf3e6c8), v);
    else if (m == SET_BLACK) al = mix(hex(0x1b1310), hex(0x3a2820), v);
    else if (m == RAW) { al = mix(hex(0xb98f59), hex(0xdfbf8b), fbm(p * vec3(10., 10., 1.6), 4)); gloss = 0.; }
    else if (m == BENCH) { al = plank(p.xy, floor(p.y / 1.3) + 3., 0x4a2f1c, 0x8a5f3b); blur = .25; }
    else if (m == WALL) { float x = fract(p.x / 1.6); al = plank(p.zx, floor(p.x / 1.6) + 60., 0x21150d, 0x3f2918) * mix(.3, 1., smoothstep(0., .02, min(x, 1. - x))); gloss = .02; blur = .4; }
    else if (m == SHELF) { al = plank(p.xz, 90. + floor(p.z), 0x3b2314, 0x693f25); blur = .2; }
    else if (m == HANDLE) { al = mix(hex(0x4a2414), hex(0x74452a), v); blur = .08; }
    else if (m == IRON) { al = hex(0x33251b); gloss = .06; blur = .22; }
    else if (m == GLAZE) { al = p.y < 5. ? hex(0x9a3418) : hex(0x33241a); gloss = .07; blur = .03; }
    else { metal = true; al = m == GOLD ? vec3(1., .60, .20) : m == BRASS ? vec3(.92, .62, .28) : vec3(.38, .29, .21); blur = m == GOLD ? .16 : .18; }
    if (m == WHITE || m == BLACK) {
      // Gold stands a little proud of the wood, so its edges catch the light.
      float wide = m == WHITE ? .023 : .019; vec2 s = seam(p, m);
      wide *= .7 + .9 * noise(p * 3.1);
      al *= .86 + .28 * s.y;
      if (s.x < wide * 1.7) {
        vec3 slope; for (int k = min(0, iSample); k < 3; k++) slope[k] = (seam(p + .004 * vec3(k == 0, k == 1, k == 2), m).x - s.x) / .004;
        slope -= n * dot(slope, n);
        // Measured along the surface: where a crack runs flat under it, the seam would be a blot.
        s.x /= clamp(length(slope), .15, 1.);
        if (s.x < wide) {
          metal = true; al = vec3(1., .60, .20); blur = .30;
          n = normalize(n - slope * .75 * smoothstep(0., wide, s.x) + .10 * (hash33(floor(p * 90.)) - .5));
        } else al *= mix(.30, 1., smoothstep(wide, wide * 1.7, s.x));
      }
    }
    vec3 q = p + n * .006;
    if (metal ? rnd() < .55 : rnd() < gloss + (m == RAW || m == WALL || m == BENCH ? .1 : .8) * pow(1. - clamp(dot(-d, n), 0., 1.), 5.)) {
      if (metal) thr *= al;
      o = q; d = normalize(reflect(d, n) + blur * cosineDir(n)); if (dot(d, n) < 0.) d = reflect(d, n); mirror = true; continue;
    }
    // One of the three lights, picked by chance. The sun only shines at the back.
    float pick = rnd(), reach = 26., m2; bool back = p.y > 5.; float share = back ? .30 : .52; vec3 L, light;
    if (back && pick > .62) { L = coneDir(SUN, .012); light = SUN_COLOR * (dot(n, SUN) > 0. ? pane(q + .45 * (vec3(rnd(), rnd(), rnd()) - .5)) : 0.) / .38; }
    else {
      bool key = pick < share; L = key ? KEY + (vec3(rnd(), rnd(), rnd()) - .5) * 3.2 - q : LAMP + (vec3(rnd(), rnd(), rnd()) - .5) * .34 - q;
      reach = length(L); L /= reach; // Toward the back the lamp is weaker, or it would burn out what is next to it, and the key light warmer.
      float deep = smoothstep(2., 8., p.y);
      light = key ? KEY_COLOR * mix(vec3(1), vec3(.72, .50, .33), deep) / share / (reach * reach) : LAMP_COLOR * mix(158., 96., deep) / (back ? .32 : .48) / (reach * reach + 36. * deep);
    }
    if (dot(n, L) > 0. && light.x > 0. && (march(q, L, reach, m2) < 0. || m2 == BULB)) sum += thr * al * light * dot(n, L);
    thr *= al; o = q; d = cosineDir(n); mirror = false;
  }
  return vec4(min(sum, vec3(2.2)), 1);
}
