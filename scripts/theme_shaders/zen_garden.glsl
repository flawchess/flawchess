// The Zen Garden close up. SCENE: 2 a water basin in moss, in a clay dish on the veranda
// (zen_veranda.glsl), for the lower left page corner; 3 the board, from straight above: stone slabs in raked gravel; 4 the board of the mini boards.
#include "common.glsl"

#if SCENE == 2
const vec3 SUN = normalize(vec3(-.66, -.42, .62));  // as in zen_temple.glsl
#else
const vec3 SUN = normalize(vec3(-.62, .50, .62));
#endif
const int SAND = 0, ROCK = 1, MOSS = 2, LEAF = 3, BAMBOO = 4, WATER = 5, SLAB = 6, PEBBLE = 7, FLOOR = 8, DISH = 9;
#if SCENE == 3 || SCENE == 4
const float TOP = .5;
#else
const float TOP = 2.2;
#endif
#if SCENE == 4
const float PITCH = .30;
#else
const float PITCH = .205;
#endif
const float RINGS = PITCH * 6.5;

// ---- layout
#if SCENE == 2
const int N_ROCKS = 3;
const vec4 ROCK_AT[3] = vec4[3](vec4(2.95, 3.35, 0, 1.1), vec4(4.5, .72, 0, 2.2), vec4(1.55, .72, 0, .4));
const vec3 ROCK_R[3] = vec3[3](vec3(.42, .34, .4), vec3(.42, .36, .38), vec3(.3, .24, .22));
#else
const int N_ROCKS = 0;
const vec4 ROCK_AT[1] = vec4[1](vec4(0));
const vec3 ROCK_R[1] = vec3[1](vec3(1));
#endif
const vec2 BASIN = vec2(3.0, 1.75);

float ell(vec2 p, vec2 c, vec2 r) { vec2 q = (p - c) / r; return (length(q) - 1.) * min(r.x, r.y); }
// Outline of the moss, from which the rings are raked outward.
float island(vec2 p) {
#if SCENE == 2
  return smin(ell(p, vec2(3.1, 1.7), vec2(2.05, 1.75)), ell(p, vec2(2.9, 3.35), vec2(.75, .65)), .7);
#else
  return 9.;
#endif
}

// ---- parts
float rockSdf(vec3 p, int k) {
  vec3 r = ROCK_R[k];
  p -= vec3(ROCK_AT[k].xy, r.z * .12);
  p.xy *= rot(ROCK_AT[k].w);
  vec3 q = p / r; float m = min(r.x, min(r.y, r.z));
  float d = (length(q) - 1.) * m;
  if (d > .3) return d - .12;
  for (int i = 0; i < 10; i++) {
    float s = float(i) + float(k) * 13.;
    vec3 n = normalize(vec3(hash1(s) - .5, hash1(s + .31) - .5, hash1(s + .63) * .75 - .1));
    d = smax(d, (dot(q, n) - .60 - .26 * hash1(s + .87)) * m, .09 * m);
  }
  vec3 s = p + float(k) * 7.;
  d += (fbm(s * 2.4, 3) - .5) * .20 * m;
  float crack = abs(fbm(s * vec3(2.2, 2.2, 3.4) + 9., 4) - .5);
  d += .045 * smoothstep(.05, .0, crack) * m;
  d -= (fbm(s * 13., 4) - .5) * .055;
  return d;
}

float mossHeight(vec2 p, float edge) {
  // Cushions, made of tiny stars.
  float swell = 1. - exp(-max(-edge, 0.) * 4.);
  vec2 c = cells(p * 2.6 + 3.);
  float h = (.10 + .13 * (1. - c.x * c.x)) * swell + .07 * (fbm(p * 1.7, 3) - .4) * swell;
  vec2 s = cells(p * 34.);
  vec2 t = cells(p * 19. + 7.);
  return h + (.030 * (1. - s.x) + .022 * (1. - t.x)) * smoothstep(0., .04, -edge) - .02;
}

float maple(vec2 p, float size) {
  p /= size;
  float a = atan(p.x, p.y), r = length(p);
  float d = 9.;
  for (int i = -3; i <= 3; i++) {
    float t = float(i) * .70; float len = 1. - .085 * float(i * i) ;
    vec2 q = rot(t) * p;
    float u = clamp(q.y / len, 0., 1.);
    float w = .17 * sin(PI * pow(u, .62)) * (1. - .35 * u) + .012 * abs(sin(u * 40.)) * (1. - u);
    d = min(d, max(abs(q.x) - w, max(q.y - len, -q.y)));
  }
  d = min(d, length(p) - .11);
  d = min(d, max(abs(p.x + .06 * sin(p.y * 3.)) - .016, max(p.y, -p.y - .85)));
  return d * size;
}

#if SCENE == 2
const int N_LEAVES = 6;
const vec4 LEAF_AT[6] = vec4[6](vec4(3.42, 1.42, .25, .9), vec4(.95, 1.62, .27, 2.2), vec4(1.65, 3.5, .30, 5.6), vec4(4.35, 3.0, .25, 3.7), vec4(4.72, 1.9, .22, .1), vec4(2.35, .42, .22, 4.5));
#else
const int N_LEAVES = 0;
const vec4 LEAF_AT[1] = vec4[1](vec4(0));
#endif

float bambooHandle(vec3 p, out float along) {
  vec3 a = vec3(BASIN + vec2(-2.35, .95), 1.18), b = vec3(BASIN + vec2(.72, -.17), 1.22);
  vec3 q = p - a, d = b - a; float l = length(d); d /= l; along = dot(q, d);
  float node = smoothstep(.035, .0, abs(mod(along + .3, .86) - .43));
  return length(q - d * clamp(along, 0., l)) - .058 - .014 * node;
}
float bambooCup(vec3 p) {
  vec3 c = vec3(BASIN + vec2(.98, -.28), 1.2);
  vec3 ax = normalize(vec3(.32, -.12, .95));
  vec3 q = p - c; float h = dot(q, ax); float r = length(q - ax * h);
  float outer = sdRod(vec2(r, h), .34, .27, .02);
  return max(outer, -sdRod(vec2(r, h - .08), .285, .3, .02));
}

float rakeHeight(vec2 p) {
  float wob = texture(iTex0, p * .021).r - .5, d = island(p) + wob * .12, ph;
#if SCENE == 3 || SCENE == 4
  ph = (p.y + wob * .22) / PITCH;
  float edge = 9.;
#else
  float line = p.y + .34 * sin(p.x * .31 + .8) + .10 * sin(p.x * .83 + 2.) + wob * .5;
  ph = (d < RINGS ? d : line) / PITCH;
  float edge = abs(d - RINGS);
#endif
  float g = texture(iTex0, p * .23).g - .5, f = texture(iTex0, p * .61).b - .5;
  float h = pow(.5 + .5 * cos(2. * PI * ph + g * .5), .82) * .062;
  h = mix(.060, h, smoothstep(.0, .05, edge));
  return h + g * .012 + f * .016 + (texture(iTex0, p * 1.27).a - .5) * .016;
}

float slabSdf(vec3 p, out vec2 id) {
#if SCENE == 3 || SCENE == 4
  id = floor(p.xy);
  // Neighbours too: a stone reaches past the middle of its own cell only by its shadow.
  vec2 q = p.xy - id - .5;
  bool dark = mod(id.x + id.y, 2.) < .5;
  if (!dark) { vec2 a = abs(q); vec2 s = a.x > a.y ? vec2(sign(q.x), 0) : vec2(0, sign(q.y)); id += s; q -= s; }
  float h = hash21(id + 4.);
  q *= rot((h - .5) * .012);
  float wob = (texture(iTex0, p.xy * .11 + h).r - .5) * .055 + (texture(iTex0, p.xy * .5).g - .5) * .016;
  float d2 = sdBox2(q, vec2(.481), .075) + wob;
  float top = .115 + (h - .5) * .02 + (q.x * (h - .5) + q.y * (hash21(id) - .5)) * .02;
  top += (texture(iTex0, p.xy * .17 + h).r - .5) * .030 + (texture(iTex0, p.xy * .9).b - .5) * .016;
  float dz = p.z - top;
  vec2 e = vec2(d2, dz) + .045;
  return length(max(e, 0.)) + min(max(e.x, e.y), 0.) - .045;
#else
  id = vec2(0); return 9.;
#endif
}

vec2 best(vec2 a, float d, int m) { return d < a.x ? vec2(d, m) : a; }

#if SCENE == 2
const float DOWN = -.42;  // the floor under the dish
// An oval dish of dark clay, as for viewing stones: a flared wall with a lip, on low feet.
float dishSdf(vec3 p, out float inside) {
  const vec2 AT = vec2(3.08, 1.86), R = vec2(2.92, 2.72);
  float e = ell(p.xy, AT, R) - .16 * smoothstep(DOWN, .2, p.z) + .16;
  inside = e + .13;
  float wall = max(abs(e + .065) - .065, max(p.z - .17, DOWN + .10 - p.z));
  wall = smin(wall, length(vec2(e + .03, p.z - .17)) - .075, .04);
  float base = max(e, abs(p.z - DOWN - .16) - .06);
  float feet = max(length(abs(p.xy - AT) - R * vec2(.62, .60)) - .34, abs(p.z - DOWN - .06) - .07);
  return min(min(wall, base), feet) * .8;
}
#endif

vec2 map(vec3 p) {
  vec2 res = vec2((p.z - rakeHeight(p.xy)) * .75, SAND);
#if SCENE == 2
  float inside, dish = dishSdf(p, inside);
  res.x = max(res.x, max(inside * .8, -.25 - p.z));
  res = best(best(res, p.z - DOWN, FLOOR), dish, DISH);
#endif
#if SCENE == 3 || SCENE == 4
  vec2 id; res = best(res, slabSdf(p, id) * .85, SLAB);
#else
  float edge = island(p.xy) + (texture(iTex0, p.xy * .09).r - .5) * .34 + (texture(iTex0, p.xy * .33).g - .5) * .16;
  if (edge < .3) res = best(res, max((p.z - mossHeight(p.xy, edge)) * .5, edge * .6), MOSS);
  for (int i = 0; i < N_ROCKS; i++) res = best(res, rockSdf(p, i) * .7, ROCK);
  for (int i = 0; i < N_LEAVES; i++) {
    vec4 l = LEAF_AT[i]; vec2 q = p.xy - l.xy; float r = length(q);
    if (r > l.z * 1.3) { res.x = min(res.x, max(r - l.z * 1.15, .02)); continue; }
    q *= rot(l.w);
    float z = .085 + l.z * (.22 * pow(r / l.z, 2.) + .10 * sin(q.x / l.z * 4. + float(i)));
#if SCENE == 2
    if (i == 0) z = .975 + .012 * sin(q.x * 9.);
    if (i == 5) z += .16;
#endif
    res = best(res, max(maple(q, l.z), abs(p.z - z) - .007) * .6, LEAF);
  }
#if SCENE == 2
  // The basin: a boulder with a bowl cut into it.
  vec3 b = p - vec3(BASIN, .2);
  if (length(b.xy) < 2.2) {
    float r = length(b / vec3(1.42, 1.22, .98)) - 1.;
    float d = r * .98;
    for (int i = 0; i < 9; i++) {
      vec3 n = normalize(vec3(hash1(float(i) + 40.) - .5, hash1(float(i) + 41.3) - .5, hash1(float(i) + 42.7) * .5 - .1));
      d = smax(d, dot(b / vec3(1.3, 1.12, .9), n) - .80 - .16 * hash1(float(i) + 43.), .14);
    }
    d = smax(d, b.z - .90, .10);
    d += (fbm(b * 2.6, 3) - .5) * .10 - (fbm(b * 12., 4) - .5) * .05;
    float bowl = length(vec3(b.xy, (b.z - 1.0) * 1.1)) - .80;
    d = smax(d, -bowl, .05);
    res = best(res, d * .7, ROCK);
    float along; res = best(res, min(bambooHandle(p, along), bambooCup(p)) * .9, BAMBOO);
  }
  // Small river pebbles at its foot.
  float pe = ell(p.xy, BASIN + vec2(.0, .05), vec2(1.62, 1.42));
  if (abs(pe) < .5) {
    vec2 c = p.xy * 5.2, i0 = floor(c); 
    for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++) {
      vec2 g = i0 + vec2(x, y), o = g + .5 + .55 * (hash22(g) - .5);
      if (abs(ell(o / 5.2, BASIN + vec2(.0, .05), vec2(1.62, 1.42))) > .26) continue;
      vec3 q = vec3((c - o) * rot(hash21(g) * 6.), (p.z - .13) * 5.2);
      vec3 r = vec3(.52, .40, .30) * (.8 + .5 * hash21(g + 9.));
      res = best(res, (length(q / r) - 1.) * min(r.y, r.z) / 5.2 * .8, PEBBLE);
    }
  }
#endif
#endif
  return res;
}

const float WATER_Z = .96;
bool overBowl(vec2 p) { return SCENE == 2 && length(p - BASIN) < .84; }

float march(vec3 o, vec3 d, float tmax, out int mat) {
  float t = 0.; mat = -1;
  if (o.z > TOP && d.z < 0.) t = (TOP - o.z) / d.z;
  for (int i = 0; i < 200; i++) {
    vec3 p = o + d * t;
    if (p.z > TOP && d.z > 0.) return -1.;
    vec2 r = map(p);
    if (r.x < .0008 + .0002 * t) { mat = int(r.y + .5); return t; }
    t += r.x;
    if (t > tmax) return -1.;
  }
  mat = int(map(o + d * t).y + .5);
  return t;
}
#if SCENE == 2
#include "zen_veranda_shadow.glsl"
#endif
vec3 normalAt(vec3 p) {
  const vec2 e = vec2(.0035, -.0035);
  return normalize(e.xyy * map(p + e.xyy).x + e.yyx * map(p + e.yyx).x + e.yxy * map(p + e.yxy).x + e.xxx * map(p + e.xxx).x);
}

void surface(vec3 p, vec3 n, int mat, out vec3 al, out float gloss) {
  gloss = 0.;
  float fine = texture(iTex0, p.xy * 1.9).a, mid = texture(iTex0, p.xy * .31).g, broad = texture(iTex0, p.xy * .035).r;
#if SCENE == 2
  if (mat == FLOOR) { al = BOARDS; return; }
  if (mat == DISH) {
    al = mix(hex(0x2f3a3e), hex(0x55656a), fbm(p * vec3(3., 3., 9.), 4));
    al = mix(al, hex(0x7a5a42), .5 * smoothstep(.55, .75, fbm(p * 5. + 4., 3)));
    gloss = .06; return;
  }
#endif
  if (mat == SAND) {
    // Pale granite gravel: mostly cream, a few dark and rust grains.
    vec2 c = cells(p.xy * 46.); vec2 id = floor(p.xy * 46.);
    float g = hash21(id);
    al = mix(hex(0xe9e2d2), hex(0xf6f1e6), g) * (.93 + .14 * (broad - .5)) * (.90 + .2 * fine);
    if (g > .955) al *= vec3(.62, .60, .58);
    else if (g < .03) al *= vec3(.86, .74, .62);
  } else if (mat == MOSS) {
    float t = cells(p.xy * 34.).x, h = texture(iTex0, p.xy * .12 + .4).g;
    al = mix(hex(0x4c6325), hex(0x8a9e47), smoothstep(.62, .05, t));
    al = mix(al, hex(0x7d7a2c), .55 * smoothstep(.52, .72, h));
    al = mix(al, hex(0x3f5a2b), .55 * smoothstep(.50, .30, h));
    al = mix(al, hex(0xb3b563), .45 * smoothstep(.55, .75, broad + .3 * (fine - .5)));
  } else if (mat == ROCK) {
    float f = fbm(p * 5., 4), s = fbm(p * vec3(2., 2., 9.) + 3., 3);
    al = mix(hex(0x565c5e), hex(0x9a9c97), smoothstep(.3, .7, f)) * (.75 + .5 * s);
    al = mix(al, hex(0xc4c4b8), .7 * smoothstep(.60, .70, fbm(p * 3.1 + 20., 4)) * smoothstep(.3, .8, n.z));
    al = mix(al, hex(0x8f9a72), .6 * smoothstep(.62, .70, fbm(p * 4.3 + 50., 4)) * smoothstep(.2, .8, n.z));
    al *= .82 + .36 * noise(p * 60.);
    // Moss climbs a little way up.
    float up = smoothstep(.42, .12, p.z + .35 * (fbm(p * 3., 3) - .5));
    al = mix(al, mix(hex(0x4a6124), hex(0x7d9340), noise(p * 40.)), up * .85);
  } else if (mat == LEAF) {
    int best_ = 0; float bd = 9.;
    for (int i = 0; i < N_LEAVES; i++) { float d = length(p.xy - LEAF_AT[i].xy) / LEAF_AT[i].z; if (d < bd) { bd = d; best_ = i; } }
    vec2 q = rot(LEAF_AT[best_].w) * vec2(0); q = (p.xy - LEAF_AT[best_].xy) * rot(LEAF_AT[best_].w) / LEAF_AT[best_].z;
    float hue = hash1(float(best_) * 3.1 + float(SCENE));
    al = mix(hex(0xc8321c), hex(0xe0702a), hue);
    al = mix(al, hex(0x8e1f16), .5 * smoothstep(.5, 1., bd));
    float a = atan(q.x, q.y), v = abs(mod(a + .35, .70) - .35) * length(q);
    al = mix(al, al * 1.5 + .04, .6 * smoothstep(.022, .006, v));
    gloss = .04;
  } else if (mat == BAMBOO) {
    float along; bool handle = bambooHandle(p, along) < bambooCup(p);
    float fib = noise(vec2(along * 3., atan(n.y, n.z) * 22.));
    float node = smoothstep(.05, .0, abs(mod(along + .3, .86) - .43));
    al = handle ? mix(hex(0xd8b878), hex(0xc29a56), fib) * (1. - .45 * node) : mix(hex(0xd9bd84), hex(0xb98f50), noise(p * vec3(9., 9., 30.)));
    gloss = .05;
  } else if (mat == PEBBLE) {
    vec2 c = p.xy * 5.2, i0 = floor(c); float bd = 9., h = 0.;
    for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++) {
      vec2 g = i0 + vec2(x, y); float e = length(c - g - .5 - .55 * (hash22(g) - .5));
      if (e < bd) { bd = e; h = hash21(g + 3.); }
    }
    al = mix(hex(0x474d50), hex(0xb9b7ae), h) * (.85 + .3 * noise(p * 50.));
    gloss = .05;
  } else {  // SLAB: honed granite with an uneven, weathered face
    vec2 id; slabSdf(p, id); float h = hash21(id + 11.);
    al = mix(hex(0x858f8d), hex(0x9aa29d), h) * (.97 + .22 * (texture(iTex0, p.xy * .13 + h).r - .5));
    float sp = hash21(floor(p.xy * 95.)), sq = hash21(floor(p.xy * 61.) + 9.);
    al *= .93 + .16 * sp; if (sq > .93) al *= 1.16; if (sq < .06) al *= .78;
    al = mix(al, hex(0x8b9a78), .25 * smoothstep(.58, .72, texture(iTex0, p.xy * .19 + h * 3.).g));
  }
}

vec3 sky(vec3 d) { return mix(vec3(.96, .95, .92), vec3(.74, .83, .95), smoothstep(-.1, .9, d.z)) * 1.02; }
const vec3 SUN_COLOR = vec3(1.0, .90, .74) * 2.55;

vec4 render(vec2 px) {
#if SCENE == 2
  vec2 uv = (px - .5 * iResolution) / iResolution.y;
  vec3 at = vec3(3.3, 1.75, .45), o = at + vec3(.9, -8.2, 4.9);
  vec3 f = normalize(at - o), rgt = normalize(cross(f, vec3(0, 0, 1))), up = cross(rgt, f);
  vec3 d = normalize(f * 9.6 + (rgt * uv.x + up * uv.y) * 6.7);
#else
  vec3 o = vec3(px / iResolution.x * 8., 8.), d = vec3(0, 0, -1);
#endif
  vec3 sum = vec3(0), thr = vec3(1);
  bool wet = false;
  for (int b = 0; b < 4; b++) {
    int mat; float t = march(o, d, 24., mat);
#if SCENE == 2
    if (b == 0 && t < 0.) return vec4(0);
    if (b == 0 && mat == FLOOR) return shadowOnBoards(o + d * t) * smoothstep(1., .96, px.x / iResolution.x);
#endif
    // The water is a plane, so it does not slow the march down.
    if (d.z < 0. && o.z > WATER_Z) {
      float tw = (WATER_Z - o.z) / d.z; vec3 w = o + d * tw;
      if (overBowl(w.xy) && (t < 0. || tw < t)) {
        vec2 q = w.xy - BASIN - vec2(-.12, .1); float r = length(q);
        float wave = .085 * sin(r * 30.) * exp(-r * 2.2);
        vec3 n = normalize(vec3(-q / max(r, .02) * wave + (vec2(texture(iTex0, w.xy * .2).r, texture(iTex0, w.xy * .2 + .5).r) - .5) * .05, 1));
        float f = .02 + .98 * pow(1. - max(dot(-d, n), 0.), 5.);
        if (rnd() < f + .20) { d = reflect(d, n); thr *= vec3(1.0); }
        else { d = refract(d, n, 1. / 1.33); thr *= vec3(.72, .86, .84); }
        o = w + d * .003; wet = true;
        vec3 l = coneDir(SUN, .035); vec3 hv = normalize(l - vec3(0, 0, -1) );
        if (b == 0) { int m2; float s = pow(max(dot(n, hv), 0.), 900.); if (s > .01 && march(w + n * .01, l, 9., m2) < 0.) sum += thr * s * 5.; }
        continue;
      }
    }
    if (t < 0.) { sum += thr * sky(d); break; }
    vec3 p = o + d * t, n = normalAt(p), al; float gloss;
    if (dot(n, d) > 0.) n = -n;
    surface(p, n, mat, al, gloss);
    if (wet && mat == ROCK) al *= vec3(.60, .66, .62);
    if (mat == SAND || mat == SLAB) {
      vec2 j = vec2(texture(iTex0, p.xy * 1.33).a, texture(iTex0, p.yx * 1.33 + .4).a) - .5;
      n = normalize(n + vec3(j, 0) * (mat == SAND ? .55 : .22));
    }
    vec3 q = p + n * .004;
    if (gloss > 0. && rnd() < gloss + .3 * pow(1. - max(dot(-d, n), 0.), 5.)) { o = q; d = normalize(reflect(d, n) + .12 * cosineDir(n)); continue; }
    vec3 l = coneDir(SUN, .013); float nl = dot(n, l);
    if (mat == MOSS) nl = max(nl, 0.) * .75 + .22;
    if (nl > 0.) {
      int m2;
      if (march(q, l, 9., m2) < 0.) sum += thr * al * SUN_COLOR * nl;
      else if (mat == LEAF) sum += thr * al * SUN_COLOR * .12;
    }
    thr *= al;
    o = q; d = cosineDir(n);
  }
  return vec4(sum, 1);
}
