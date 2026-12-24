// The Zen Garden's landscape, seen at eye level from the edge of the raked gravel: rock islands, the
// hall of a temple, a pagoda, maples, and hills that fade into the mist like ink washes. Meters; y
// runs away from the viewer.
#include "common.glsl"

// Late in the afternoon: long shadows across the gravel, gold on everything that faces the sun.
const vec3 SUN = normalize(vec3(-.72, -.36, .43));
const vec3 SUN_COLOR = vec3(1.0, .74, .45) * 4.6;
// The sky is painted brighter than the light it casts, or the gravel would lose its relief.
const float SKYLIGHT = .55;
const float EYE = 2.35;
const int SAND = 0, ROCK = 1, MOSS = 2, WOOD = 3, PLASTER = 4, SHOJI = 5, TILE = 6, STONE = 7, BUSH = 8, GOLD = 9;
const float PITCH = .27, RINGS = PITCH * 5.5;

vec3 sky(vec3 d) {
  float h = max(d.z, 0.);
  vec3 c = mix(vec3(3.3, 2.18, 1.20), vec3(2.9, 2.30, 1.62), smoothstep(.0, .20, h));
  c = mix(c, vec3(1.45, 1.86, 1.98), smoothstep(.10, .50, h));
  float s = max(dot(normalize(vec3(d.xy, h)), normalize(vec3(-.55, .8, .30))), 0.);
  c += vec3(1., .60, .26) * .95 * pow(s, 6.);
  // Long veils of cloud, like strokes of a wet brush.
  vec2 q = vec2(d.x / (d.y + .2), h);
  float cl = fbm(vec2(q.x * 1.5 + 3., q.y * 13.) + .8 * fbm(q * vec2(2.5, 9.), 3), 5);
  return mix(c, vec3(3.6, 3.25, 2.7), .60 * smoothstep(.46, .74, cl) * smoothstep(.03, .15, h));
}
vec3 mist(vec3 c, float t, float z) {
  float k = 1. - exp(-t * .0021 * exp(-max(z, 0.) * .010));
  return mix(c, vec3(2.15, 1.62, 1.08), k);
}

// ---- the garden
const int N_ROCKS = 9;
// x, y, turn, seed; radii
const vec4 ROCK_AT[9] = vec4[9](
  vec4(-2.7, 11.6, .3, 1.), vec4(-1.55, 11.0, 1.7, 2.), vec4(-3.7, 10.9, 2.4, 3.), vec4(3.9, 14.4, 1.0, 4.), vec4(5.05, 15.0, .2, 5.),
  vec4(.4, 21.0, .7, 6.), vec4(1.55, 20.6, 2.0, 7.), vec4(9.2, 21.4, 1.2, 8.), vec4(-8.0, 20.8, .1, 9.));
const vec3 ROCK_R[9] = vec3[9](vec3(.62, .50, 1.15), vec3(.48, .40, .42), vec3(.42, .36, .55), vec3(.85, .58, .52), vec3(.50, .42, .95),
  vec3(.95, .6, .62), vec3(.42, .36, .36), vec3(.7, .5, 1.05), vec3(.9, .6, .9));
float ell(vec2 p, vec2 c, vec2 r) { vec2 q = (p - c) / r; return (length(q) - 1.) * min(r.x, r.y); }
float island(vec2 p) {
  float a = smin(ell(p, vec2(-2.7, 11.3), vec2(1.75, 1.15)), ell(p, vec2(-1.5, 11.0), vec2(.95, .75)), .5);
  a = min(a, smin(ell(p, vec2(4.2, 14.5), vec2(1.55, 1.0)), ell(p, vec2(5.1, 15.0), vec2(.95, .8)), .5));
  a = min(a, ell(p, vec2(.85, 20.8), vec2(1.95, 1.05)));
  a = min(a, ell(p, vec2(9.2, 21.4), vec2(1.5, .95)));
  return min(a, ell(p, vec2(-8.0, 20.8), vec2(1.8, 1.1)));
}
// Where the raked court ends: moss on both sides and in front of the hall.
float shore(vec2 p) {
  float w = .7 * sin(p.x * .33 + 1.) + .35 * sin(p.x * .9) + .25 * sin(p.y * .8);
  float back = p.y - 25.0 - w, left = -p.x - 9.8 - .10 * p.y - .9 * sin(p.y * .33 + .6), right = p.x - 9.4 - .08 * p.y - .8 * sin(p.y * .37 + 2.);
  return max(back, max(left, right));
}
float rake(vec2 p) {
  float wob = texture(iTex0, p * .021).r - .5, d = island(p) + wob * .10, ph;
  // The rows run away from the viewer in one slow bend.
  float row = p.x + 1.5 * sin(p.y * .16 + .4) + .3 * sin(p.y * .41) + wob * .3;
  ph = (d < RINGS ? d : row) / PITCH;
  float g = texture(iTex0, p * .23).g - .5, f = texture(iTex0, p * .61).b - .5;
  float h = pow(.5 + .5 * cos(2. * PI * ph + g * .4), .8) * .085;
  h = mix(.075, h, smoothstep(.0, .06, abs(d - RINGS)));
  return h + g * .012 + f * .014;
}
float mossHeight(vec2 p, float e) {
  float swell = 1. - exp(-max(-e, 0.) * 2.6);
  vec2 c = cells(p * 1.25 + 3.);
  float h = (.16 + .13 * (1. - c.x * c.x)) * swell + .20 * (fbm(p * .55, 3) - .35) * swell;
  return h + .030 * (1. - cells(p * 15.).x) * smoothstep(0., .06, -e) + .018 * noise(p * 40.) - .02;
}
float ground(vec2 p, out int mat) {
  float wob = (texture(iTex0, p * .07).r - .5) * .4 + (texture(iTex0, p * .33).g - .5) * .16;
  float e = min(island(p) + wob * .7, -shore(p) + wob);
  float s = rake(p), m = e < .2 ? mossHeight(p, e) : -1.;
  mat = m > s ? MOSS : SAND; return max(s, m);
}
float rockSdf(vec3 p, int k) {
  vec3 r = ROCK_R[k]; p -= vec3(ROCK_AT[k].xy, r.z * .15); p.xy *= rot(ROCK_AT[k].z);
  vec3 q = p / r; float m = min(r.x, min(r.y, r.z)), d = (length(q) - 1.) * m;
  if (d > .3) return d - .12;
  for (int i = 0; i < 9; i++) {
    float s = float(i) + ROCK_AT[k].w * 13.;
    vec3 n = normalize(vec3(hash1(s) - .5, hash1(s + .31) - .5, hash1(s + .63) * .7 - .1));
    d = smax(d, (dot(q, n) - .60 - .26 * hash1(s + .87)) * m, .08 * m);
  }
  vec3 s = p + ROCK_AT[k].w * 7.;
  return d + (fbm(s * 2.4, 3) - .5) * .2 * m + .05 * smoothstep(.05, .0, abs(fbm(s * vec3(2.2, 2.2, 3.4) + 9., 4) - .5)) * m - (fbm(s * 11., 4) - .5) * .05;
}
// Azaleas, clipped round, along the foot of the hall and the wall.
const int N_BUSH = 13;
const vec4 BUSHES[13] = vec4[13](vec4(-9.6, 27.6, 1.25, .9), vec4(-7.6, 28.6, 1.0, .75), vec4(-12.4, 26.6, 1.6, 1.15), vec4(-15.2, 28.0, 1.3, 1.0), vec4(15.2, 27.0, 1.35, 1.0), vec4(17.4, 26.0, 1.6, 1.2), vec4(13.2, 28.2, .9, .65), vec4(20.4, 27.4, 1.4, 1.),
  vec4(-14.0, 21.6, 1.35, 1.0), vec4(12.9, 20.4, 1.2, .9), vec4(-12.2, 15.6, 1.0, .75), vec4(11.8, 14.4, 1.05, .8), vec4(-18.4, 26., 1.7, 1.3));
float bushes(vec3 p) {
  float d = 9.;
  for (int i = 0; i < N_BUSH; i++) {
    vec4 b = BUSHES[i]; vec3 q = p - vec3(b.xy, .12 + b.w * .30), r = vec3(b.z, b.z * .9, b.w * .80);
    float e = (length(q / r) - 1.) * r.z; if (e < .4) e += (.5 - fbm(p * 2.2, 2)) * .16 - .07 * (noise(p * 17.) + .6 * noise(p * 41.) - .8);
    d = min(d, e);
  }
  return d;
}

// ---- roofs: the slope rises from the eaves in a hollow curve, and the corners lift
// half: half size at the eaves; gable: how far the gable stands in from the end, 99 for a pyramid
float roofTop(vec2 q, vec2 half_, float gable, float eave, float k1, float k2, float lift, out vec2 uv, out float ridge) {
  vec2 a = half_ - abs(q); bool end = a.x < a.y && a.x < gable;
  float t = end ? a.x : a.y;
  uv = end ? vec2(q.y, t) : vec2(q.x, t);
  float c = clamp(1. - max(a.x, a.y) / (half_.y * .95), 0., 1.);
  float h = eave + k1 * t + k2 * t * t + lift * c * c * c * exp(-t * .5);
  // Ridges: down the hips, and along the edge of the gable.
  ridge = a.x < gable + .2 ? abs(a.x - a.y) * .7 : 9.;
  if (a.x >= gable - .25 && a.y > gable) ridge = min(ridge, abs(a.x - gable - .22));
  return h;
}
float tiles(vec2 uv, float ridge, float size) {
  float u = abs(fract(uv.x / size) - .5) * 2.;                       // round cover tiles, side by side
  float v = fract(uv.y / (size * 1.15));                             // rows that overlap
  float h = size * (.30 * sqrt(max(0., 1. - pow(u / .52, 2.))) - .07 * v);
  float r = size * 1.05; if (ridge < r) h = max(h, size * (.55 + .55 * sqrt(1. - ridge * ridge / (r * r))));
  return h;
}

const vec3 HALL = vec3(4.6, 37.5, 0.);
const vec2 BODY = vec2(9.6, 5.2), EAVES = vec2(12.6, 8.2);
const float FLOOR_Z = 1.25, WALL_TOP = 4.75, EAVE_Z = 5.05;
vec2 best(vec2 a, float d, int m) { return d < a.x ? vec2(d, m) : a; }

vec2 hall(vec3 p) {
  p -= HALL;
  float far = sdBox(p - vec3(0, 0, 6.5), vec3(13.4, 9., 7.), 0.);
  if (far > 1.) return vec2(far, TILE);
  vec2 res = vec2(9, 0), uv; float ridge, face = p.y + BODY.y;
  // Roof: tiles above, rafters below.
  float top = roofTop(p.xy, EAVES, 3.4, EAVE_Z, .40, .060, .75, uv, ridge);
  float edge = max(abs(p.x) - EAVES.x, abs(p.y) - EAVES.y);
  float roof = max((p.z - top - tiles(uv, ridge, .34)) * .62, max(edge, (top - .26 - p.z) * .8));
  if (uv.y > .45) roof = max(roof, -(max(p.z - top + .30, .35 - uv.y)));
  res = best(res, roof, TILE);
  float raft = max(max(abs(p.z - top + .38) - .09, abs(fract(uv.x / .42) - .5) * .42 - .075), max(edge + .16, uv.y - 3.4));
  res = best(res, raft * .7, WOOD);
  res = best(res, max(max(abs(p.z - top + .24) - .075, edge + .02), .0 - edge - .22) * .8, WOOD);
  // The main ridge, with its end tiles.
  float w = EAVES.x - 3.35;
  float bend = .35 * pow(abs(p.x) / w, 4.);
  res = best(res, sdBox(p - vec3(0, 0, 12.55 + bend), vec3(w, .26, .52), .06) - .05 * step(.5, fract(p.z / .2)) * step(abs(p.y), .4), TILE);
  res = best(res, sdRod(vec2(length(p.yz - vec2(0, 13.12 + bend)), p.x), .17, w + .1, .05), TILE);
  vec3 g = vec3(abs(p.x) - w - .02, p.y, p.z - 12.8 - .35);
  res = best(res, max(length(g * vec3(1, .95, .7)) - .62, abs(g.x) - .14) * .8, TILE);
  // The body: a plinth, a veranda around it, posts and beams.
  res = best(res, sdBox(p - vec3(0, 0, .22), vec3(BODY + 2.0, .22), .04), STONE);
  res = best(res, sdBox(p - vec3(0, 0, FLOOR_Z - .07), vec3(BODY + 1.75, .09), .02), WOOD);
  vec2 bay = vec2(BODY.x / 4.5, 0.); float cx = (fract(p.x / bay.x + .5) - .5) * bay.x;
  float inX = abs(p.x) - BODY.x - .2;
  res = best(res, max(sdBox2(vec2(cx, face), vec2(.13), .02), max(abs(p.z - 2.9) - 2.0, inX)), WOOD);
  res = best(res, max(sdBox2(vec2(cx, face + 1.62), vec2(.09), .01), max(abs(p.z - .75) - .5, inX)), WOOD);
  res = best(res, max(sdBox2(vec2(cx, face + 1.62), vec2(.085), .01), max(abs(p.z - 3.1) - 2.0, inX)), WOOD);
  float bodyBox = sdBox(p - vec3(0, 0, 3.0), vec3(BODY, 2.0), .01);
  res = best(res, bodyBox, p.z > 3.72 ? PLASTER : SHOJI);
  // Beams across, and the railing of the veranda.
  float b = min(abs(p.z - 3.72) - .11, min(abs(p.z - 4.72) - .15, abs(p.z - 1.38) - .08));
  res = best(res, max(max(b, abs(face) - .10), inX), WOOD);
  res = best(res, max(max(abs(p.z - 4.78) - .12, abs(face + 1.62) - .09), inX), WOOD);
  // Bracket blocks under the eaves.
  res = best(res, sdBox(vec3(cx, face + .45, p.z - 4.72), vec3(.34, .5, .09), .02), WOOD);
  // Steps up to the middle.
  for (int i = 0; i < 4; i++) { float s = float(i); res = best(res, sdBox(p - vec3(0, -BODY.y - 2.1 - s * .36, (1.05 - s * .27) * .5), vec3(1.9, .19, (1.05 - s * .27) * .5), .02), STONE); }
  // The gable's face.
  res = best(res, max(max(abs(p.x) - EAVES.x + 3.85, p.z - top + .40), 5.5 - p.z) * .7, PLASTER);
  return res;
}
const vec3 PAGODA = vec3(-25.6, 62., 1.4);
vec2 pagoda(vec3 p) {
  p -= PAGODA;
  float far = sdBox(p - vec3(0, 0, 13.), vec3(6.4, 6.4, 13.8), 0.);
  if (far > 1.) return vec2(far, TILE);
  p.xy *= rot(.22);
  vec2 res = vec2(9, 0);
  for (int i = 0; i < 3; i++) {
    float s = float(i), z0 = s * 5.4, body = 3.0 - .42 * s, eave = 5.7 - .55 * s; vec2 uv; float ridge;
    float top = roofTop(p.xy, vec2(eave), 99., z0 + 4.0, .30, .055, .95, uv, ridge);
    float e = max(abs(p.x), abs(p.y)) - eave;
    res = best(res, max((p.z - top - tiles(uv, ridge, .36)) * .62, max(e, (top - .30 - p.z) * .8)), TILE);
    float raft = max(max(abs(p.z - top + .42) - .10, abs(fract(uv.x / .5) - .5) * .5 - .10), max(e + .2, uv.y - 3.2));
    res = best(res, raft * .7, WOOD);
    res = best(res, sdBox(p - vec3(0, 0, z0 + 2.2), vec3(vec2(body), 2.3), .02), abs(fract(p.z / 5.4) - .40) < .14 ? PLASTER : WOOD);
    vec2 q = abs(p.xy); float m = min(q.x, q.y), f = max(q.x, q.y);
    float post = min(abs(m - body * .36), abs(m - body)) - .14;
    res = best(res, max(max(post, abs(f - body) - .12), abs(p.z - z0 - 2.2) - 2.3), WOOD);
    res = best(res, max(abs(f - body - .75) - .06, min(abs(p.z - z0 - 1.05), abs(p.z - z0 - .7)) - .05), WOOD);
    res = best(res, sdBox(p - vec3(0, 0, z0 + .18), vec3(vec2(body + .85), .12), .02), WOOD);
    res = best(res, sdBox(p - vec3(0, 0, z0 + 3.75), vec3(vec2(body + .55), .16), .02), WOOD);
  }
  // The spire with its nine rings.
  float r = length(p.xy); res = best(res, sdRod(vec2(r, p.z - 21.4), .09, 4.2, .02), GOLD);
  res = best(res, max(abs(r - .42 + .02 * (p.z - 18.)) - .06, max(abs(fract(p.z / .5) - .5) * .5 - .09, abs(p.z - 20.6) - 2.25)), GOLD);
  res = best(res, length(p - vec3(0, 0, 25.1)) - .22, GOLD);
  res = best(res, sdBox(p - vec3(0, 0, 17.4), vec3(.6, .6, .35), .05), GOLD);
  return res;
}
// An earthen wall under its own small roof closes the garden.
vec2 wall(vec3 p) {
  p.y -= 32.5; float inside = max(abs(p.x - 4.6) - 200., -(abs(p.x - 4.6) - 11.9));
  if (abs(p.y) > 1.6 || p.z > 4.) return vec2(max(abs(p.y) - 1.2, .2), PLASTER);
  float t = .95 - abs(p.y); vec2 uv = vec2(p.x, t);
  vec2 res = vec2(sdBox2(p.yz - vec2(0, 1.2), vec2(.34, 1.25), .01), PLASTER);
  res = best(res, sdBox2(p.yz - vec2(0, .2), vec2(.42, .35), .02), STONE);
  res = best(res, max((p.z - 2.5 - .55 * t - tiles(uv, 9., .3)) * .7, max(-t, (2.38 + .5 * t - p.z) * .8)), TILE);
  res = best(res, sdBox2(p.yz - vec2(0, 3.12), vec2(.16, .20), .05), TILE);
  res.x = max(res.x, inside); return res;
}
const vec3 LAMP = vec3(-7.3, 24.6, .12);
float lamp(vec3 p) {  // a stone lantern
  p -= LAMP; float r = length(p.xy); if (r > 1.6 || p.z > 3.2) return max(r - 1.1, max(p.z - 2.9, .2));
  float a = atan(p.y, p.x), six = cos(mod(a + .3, PI / 3.) - PI / 6.), s = r * six;
  float d = max(s - .46, abs(p.z - .1) - .14);
  d = min(d, sdRod(vec2(r, p.z - .75), .17 + .03 * cos((p.z - .75) * 7.), .60, .02));
  d = min(d, max(s - .42 + .35 * max(1.42 - p.z, 0.), abs(p.z - 1.38) - .11));
  float box = max(s - .27, abs(p.z - 1.69) - .23); vec2 q = abs(p.xy * rot(.3)); box = max(box, -max(max(min(q.x, q.y) - .10, abs(p.z - 1.69) - .13), -.05));
  d = min(d, box);
  float t = .66 - s; d = min(d, max(max(p.z - 1.93 - .34 * t - .45 * t * t - .10 * smoothstep(.2, .0, t), 1.90 + .12 * smoothstep(.2, .0, t) - p.z), -t) * .7);
  d = min(d, length((p - vec3(0, 0, 2.47)) * vec3(1, 1, .8)) - .13);
  return d - .012 * noise(p * 30.);
}

vec2 map(vec3 p) {
  vec2 res = vec2(1e3, 0);
  if (p.y < 34.) {
    int m; float g = ground(p.xy, m); res = vec2((p.z - g) * (p.z - g > .3 ? .8 : .62), m);
    if (p.z < 1.7 && p.y < 22.) for (int i = 0; i < N_ROCKS; i++) res = best(res, rockSdf(p, i) * .7, ROCK);
    if (p.z < 2.6) res = best(res, bushes(p) * .7, BUSH); else res.x = min(res.x, max(p.z - 2.2, .1));
    res = best(res, lamp(p) * .85, STONE);
  } else res = vec2(p.z - .2, MOSS);
  vec2 h = hall(p); if (h.x < res.x) res = h;
  h = wall(p); if (h.x < res.x) res = h;
  h = pagoda(p); if (h.x < res.x) res = h;
  return res;
}

// ---- trees: pictures that stand upright. Color is stored as sqrt(radiance / 4).
bool tree(sampler2D atlas, float kinds, float kind, vec2 uv, bool flip, out vec3 col) {
  if (abs(uv.x) > .496 || uv.y < 0. || uv.y > .995) return false;
  if (flip) uv.x = -uv.x;
  vec4 c = texture(atlas, vec2((uv.x + .5 + kind) / kinds, uv.y));
  if (c.a < rnd()) return false;
  c.rgb /= max(c.a, .01); col = c.rgb * c.rgb * 4.; return true;
}
const int N_TREES = 7;
// x, y, height, kind (0 maple, 1 pine; plus 10: mirrored)
const vec4 TREES[7] = vec4[7](vec4(-12.6, 24.2, 9.0, 1.), vec4(13.0, 24.6, 9.0, 0.), vec4(-19.6, 29.5, 8.6, 10.), vec4(22.6, 29.4, 10.4, 11.), vec4(19.4, 31., 9.4, 10.), vec4(-11.4, 37.6, 8.8, 10.), vec4(24., 36., 11., 0.));
bool nearTrees(vec3 o, vec3 d, float tmax, out float t, out vec3 col) {
  t = tmax; bool hit = false;
  for (int i = 0; i < N_TREES; i++) {
    vec4 T = TREES[i]; float tt = (T.y - o.y) / d.y; if (tt < .02 || tt > t) continue;
    vec3 p = o + d * tt, c;
    if (tree(iTex1, 2., mod(T.w, 10.), vec2(p.x - T.x, p.z - .1) / T.z, T.w > 5., c)) { t = tt; col = c; hit = true; }
  }
  return hit;
}
vec3 leafColor(float h) {
  if (h < .16) return vec3(.86, .13, .04); if (h < .30) return vec3(.95, .34, .05); if (h < .42) return vec3(1.0, .62, .10);
  if (h < .72) return vec3(.42, .52, .13); return vec3(.24, .38, .13);
}
// The wooded slopes behind the temple: rows of trees, each a little higher and farther away.
bool forest(vec3 o, vec3 d, float tmax, out float t, out vec3 col, out float z) {
  if (d.y <= 0.) return false;
  for (int k = 0; k < 15; k++) {
    float fk = float(k), y = 74. + 11. * fk + .9 * fk * fk; t = (y - o.y) / d.y; if (t < .02) continue; if (t > tmax) return false;
    vec3 p = o + d * t;
    float side = p.x / (y * .6), rise = 3.3 * fk * (.72 + .75 * smoothstep(.0, -.9, side) + .30 * smoothstep(.1, 1., side)) + 3. * (noise(vec2(p.x * .02, fk * .3)) - .5) * min(fk * .4, 2.);
    if (p.z > rise + 24.) continue; if (p.z < rise - 6.) { col = vec3(.05, .07, .04); z = p.z; return true; }
    float cell = 6.0, i0 = floor(p.x / cell);
    for (int j = -1; j <= 1; j++) {
      float i = i0 + float(j), h = hash21(vec2(i, k)), h2 = hash21(vec2(i, k + 40)), h3 = hash21(vec2(i + 7., k + 90));
      bool cedar = h3 > .66; float H = cedar ? mix(13., 21., h) : mix(9., 14., h);
      vec2 uv = vec2(p.x - (i + .5 + .8 * (h2 - .5)) * cell, p.z - rise + 2.5) / H; vec3 c;
      if (!cedar) uv *= vec2(.80, 1.);
      if (tree(iTex2, 4., (cedar ? 2. : 0.) + step(.5, fract(h * 17.)), uv, h2 > .5, c)) {
        col = cedar ? c * 1.15 : c * leafColor(fract(h * 7.3 + .25 * noise(vec2(i * .3, fk * .5)))) * 1.1; z = p.z; return true;
      }
    }
  }
  return false;
}
// Beyond: mountains as washes of ink, darker at the crest, dissolved in mist at the foot.
vec3 beyond(vec3 o, vec3 d) {
  vec3 c = sky(d); float x = d.x / d.y, e = d.z / d.y;
  for (int k = 3; k >= 0; k--) {
    float f = float(k), n = fbm(vec2(x * (2.6 + .9 * f) + 11.7 * f + 1.3, f), 6);
    float crest = .085 + .040 * f + .18 * (n - .42) * (1. + .25 * f) + .055 * smoothstep(.0, -.6, x) * (f + .6);
    float in_ = smoothstep(.0012, -.0012, e - crest - .004 * noise(vec2(x * 160., f)) * (1. - f * .3));
    float down = clamp((crest - e) / (.10 + .03 * f), 0., 1.);
    float grain = fbm(vec2(x * 22., e * 60.) + f * 5., 4) * .5 + .25;
    vec3 ink = mix(vec3(.36, .47, .48), vec3(1.15, 1.28, 1.26), f / 3.) * (.86 + .28 * grain);
    ink = mix(ink, vec3(2.35, 2.02, 1.56), smoothstep(.0, 1., down) * .90);
    c = mix(c, ink, in_);
  }
  return c;
}

// The roofs have steps in their height, so a step along the ray can end inside of them, where no light
// gets in: that made black blots along the ridges. From there, go back to where the ray entered.
float march(vec3 o, vec3 d, float tmax, out int mat) {
  float t = .004, before = 0.; mat = -1;
  for (int i = 0; i < 260; i++) {
    vec3 p = o + d * t; if (p.z > 28. && d.z > 0.) return -1.;
    if (p.y > 72. && d.y > 0.) return -1.;
    float eps = .0007 + .00022 * t; vec2 r = map(p);
    if (r.x < -eps) for (int k = 0; k < 14; k++) {
      float half_ = .5 * (before + t); vec2 h = map(o + d * half_);
      if (h.x < eps) { t = half_; r = h; } else before = half_;
    }
    if (r.x < eps) { mat = int(r.y + .5); return t; }
    before = t; t += min(r.x, 6.); if (t > tmax) return -1.;
  }
  return -1.;
}
vec3 normalAt(vec3 p, float e) {
  vec2 k = vec2(e, -e);
  return normalize(k.xyy * map(p + k.xyy).x + k.yyx * map(p + k.yyx).x + k.yxy * map(p + k.yxy).x + k.xxx * map(p + k.xxx).x);
}
// Sun that comes through: past the trees too, softly, because a crown is not solid.
float sunAt(vec3 q, vec3 l) {
  int m; if (march(q, l, 90., m) > 0.) return 0.;
  vec3 c; float t;
  // Trees are flat and face the viewer; for their shade they are turned to the sun.
  for (int i = 0; i < N_TREES; i++) {
    vec4 T = TREES[i]; vec2 f = normalize(SUN.xy); float tt = dot(T.xy - q.xy, f) / dot(l.xy, f); if (tt < .1) continue;
    vec3 p = q + l * tt; float u = dot(p.xy - T.xy, vec2(f.y, -f.x));
    if (tree(iTex1, 2., mod(T.w, 10.), vec2(u, p.z - .1) / T.z, false, c)) return 0.;
  }
  // A maple beside the viewer, out of the picture, throws its leaves' shade on the gravel.
  vec2 s = (q.xy + l.xy / l.z * 5.) * rot(.5); vec2 at = q.xy - vec2(-5.6, 5.4);
  float crown = fbm(s * .45 + 3., 3) + .20 * exp(-dot(at, at) * .05) - .16 - .022 * max(q.y - 5., 0.);
  if (crown > .47 && fbm(s * 5.5, 3) > .47) return 0.;
  return 1.;
}

void surface(vec3 p, vec3 n, int mat, out vec3 al, out float gloss) {
  gloss = 0.; float broad = texture(iTex0, p.xy * .035).r, fine = noise(p * 38.);
  if (mat == SAND) {
    float g = hash21(floor(p.xy * 70.));
    al = mix(hex(0xe6dcc6), hex(0xf7f0e0), g) * (.92 + .16 * (broad - .5)); if (g > .95) al *= .68;
    // Fallen leaves, more of them under the trees.
    vec2 c = p.xy * 3.1, i = floor(c), o = i + .5 + .5 * (hash22(i) - .5);
    float few = smoothstep(6., 12., abs(p.x) + .15 * p.y) * .16 + .012;
    if (hash21(i + 5.) < few) { vec2 q = rot(hash21(i) * 6.) * (c - o); float a = atan(q.x, q.y); if (length(q) < .24 * (.55 + .45 * abs(cos(a * 2.5)))) al = mix(hex(0xb0301a), hex(0xd98326), hash21(i + 9.)); }
  } else if (mat == MOSS) {
    float t = cells(p.xy * 15.).x, h = fbm(p.xy * .8, 3);
    al = mix(hex(0x47601f), hex(0x8da044), smoothstep(.7, .05, t)); al = mix(al, hex(0x7f7b2c), .6 * smoothstep(.50, .70, h)); al = mix(al, hex(0x3b5727), .55 * smoothstep(.48, .30, h));
    vec2 c = p.xy * 3.4, i = floor(c), o = i + .5 + .5 * (hash22(i) - .5);
    if (hash21(i + 5.) < .22 && length(c - o) < .17) al = mix(hex(0xb8341a), hex(0xe09030), hash21(i + 9.));
  } else if (mat == BUSH) {
    al = mix(hex(0x2f4a1e), hex(0x7f9640), fine * .7 + .3 * noise(p * 9.)); al = mix(al, hex(0xa8582a), .35 * smoothstep(.55, .75, fbm(p * .9 + 3., 3)));
  } else if (mat == ROCK) {
    float f = fbm(p * 4., 4); al = mix(hex(0x54595a), hex(0x9b9c95), smoothstep(.3, .7, f)) * (.75 + .5 * fbm(p * vec3(2., 2., 9.) + 3., 3));
    al = mix(al, hex(0xc6c5b6), .6 * smoothstep(.58, .70, fbm(p * 3.1 + 20., 4)) * smoothstep(.2, .8, n.z)); al *= .8 + .4 * fine;
    al = mix(al, mix(hex(0x46601f), hex(0x84983f), noise(p * 26.)), .9 * smoothstep(.55, .15, p.z + .5 * (fbm(p * 2.4, 3) - .5)));
  } else if (mat == WOOD) {
    al = mix(hex(0x4a3122), hex(0x7c5638), fbm(p * vec3(6., 6., 6.), 3)) * (.8 + .4 * noise(p * vec3(40., 40., 9.))); if (p.y > 50.) al = mix(al, hex(0x8c3a22), .45);
  } else if (mat == PLASTER) {
    al = mix(hex(0xefe5d0), hex(0xddcfb2), fbm(p * 1.3, 4)); if (abs(p.y - 32.5) < 1.) { al = mix(hex(0xdcb682), hex(0xc79a62), fbm(p * vec3(.8, .8, 3.), 4)); if (min(abs(p.z - 1.0), min(abs(p.z - 1.45), abs(p.z - 1.9))) < .03) al = hex(0xf0e6d2); }
  } else if (mat == SHOJI) {
    // Paper on a lattice above a wooden panel; the light of a lamp behind it.
    vec3 q = p - HALL; float u = q.x / (BODY.x / 4.5) + .5, leaf = fract(u * 2.);
    float rail = min(abs(leaf - .0), abs(leaf - 1.)); float gx = abs(fract(leaf * 4.) - .5), gz = abs(fract((q.z - 2.0) / .345) - .5);
    bool wood = rail < .045 || q.z < 2.0 || gx > .455 || gz > .455;
    al = wood ? hex(0x5b3e2a) * (.8 + .4 * noise(p * vec3(30., 30., 6.))) : hex(0xf6ecd6);
    if (abs(floor(u)) < .5 && !wood) al *= .9;
  } else if (mat == TILE) {
    al = mix(hex(0x4d5557), hex(0x7e8786), .6 * fbm(p * .9, 4) + .4 * hash31(floor(p * 3.))); al = mix(al, hex(0x7b8152), .28 * smoothstep(.55, .72, fbm(p * .6 + 5., 4))); gloss = .10;
  } else if (mat == STONE) { al = mix(hex(0x85857b), hex(0xb5b2a4), fbm(p * 3., 4)) * (.8 + .4 * fine); al = mix(al, hex(0x7d8a4c), .5 * smoothstep(.55, .7, fbm(p * 1.8 + 9., 3))); }
  else { al = hex(0x7a6440); gloss = .3; }
}

vec4 render(vec2 px) {
  vec2 uv = (px - iResolution * vec2(.5, .40)) / iResolution.x;
  vec3 o = vec3(0, 0, EYE), d = normalize(vec3(uv.x * 1.16, 1., uv.y * 1.16 + .02)), sum = vec3(0), thr = vec3(1);
  for (int b = 0; b < 4; b++) {
    int mat; float t = march(o, d, 160., mat), tt, z; vec3 c;
    if (nearTrees(o, d, t > 0. ? t : 400., tt, c)) {
#ifdef FAR_MASK
      return vec4(0);
#endif
      sum += thr * (b == 0 ? mist(c, tt, 0.) : c); break;
    }
#ifdef FAR_MASK  // only where the sky and the mountains are: the cranes fly there
    return vec4(t < 0. && !forest(o, d, 900., tt, c, z) ? 1. : 0.);
#endif
    if (t < 0.) {
      vec3 far = b > 1 ? sky(d) : forest(o, d, 900., tt, c, z) ? mist(c, tt * 1.5, z * .8) : beyond(o, vec3(d.x, max(d.y, .05), d.z));
      if (d.y < .05 && b > 0) far = sky(vec3(d.xy, abs(d.z)));
      sum += thr * far * (b > 0 ? SKYLIGHT : 1.); break;
    }
    vec3 p = o + d * t, n = normalAt(p, max(.004, .0004 * t)), al; float gloss; if (dot(n, d) > 0.) n = -n;
    surface(p, n, mat, al, gloss);
    float veil = b == 0 ? 1. - exp(-t * .0018) : 0.; sum += thr * veil * vec3(1.75, 1.36, .94); thr *= 1. - veil;
    if (mat == SAND) n = normalize(n + (vec3(noise(p * 60.), noise(p * 60. + 9.), .5) - .5) * .35);
    vec3 q = p + n * (.006 + .0004 * t);
    if (gloss > 0. && rnd() < gloss * .5 + .5 * pow(1. - max(dot(-d, n), 0.), 5.)) { o = q; d = normalize(reflect(d, n) + .25 * cosineDir(n)); continue; }
    if (mat == SHOJI && al.g > .5) sum += thr * vec3(1.0, .60, .26) * .62;
    vec3 l = coneDir(SUN, .02); float nl = dot(n, l); if (mat == MOSS || mat == BUSH) nl = max(nl, 0.) * .75 + .2;
    if (nl > 0.) sum += thr * al * SUN_COLOR * nl * sunAt(q, l);
    thr *= al; if (b == 2) { sum += thr * vec3(.9, .9, .85) * .5; break; }
    o = q; d = cosineDir(n);
  }
  return vec4(min(sum, vec3(10)), 1);
}
