// The page of Pawn of Exile: the nave of a ruined cathedral that drifts in the void. An eclipse stands
// behind the arcade and throws blue light through the arches; fire bowls burn at the nearest piers. What
// is worth seeing is on both sides, because the middle is behind the page's content. Meters; y runs away
// from the viewer.
#include "common.glsl"
const int STONE = 0, TILE = 1, ROCK = 2, IRON = 3, CLOTH = 4, GOLD = 5;
const float EYE = 1.9, BAY = 8., AISLE = 5., FIRST = 8.5, SPRING = 6.2, RIB = 11.5;
const float LAST = 6.;  // bays
const float R = .044;  // the eclipse's black disc, in radians
const vec3 MOON = normalize(vec3(-.445, 1., .250));
const vec3 MOON_COLOR = vec3(.36, .54, 1.25) * 3.0;
const vec3 FIRE_COLOR = vec3(1., .40, .11) * 11.;
const vec3 FIRE = vec3(3.72, 7.1, 2.35);  // and its mirror image

vec2 best(vec2 a, float d, int m) { return d < a.x ? vec2(d, m) : a; }

// ---- sky
float spire(vec2 q, float w, float h) {  // a tower with a pointed roof, foot at 0
  float body = max(abs(q.x) - w, max(-q.y, q.y - h));
  float roof = max((abs(q.x) * 3.6 + (q.y - h - w * 4.2)) * .27, h - q.y);
  float side = max((abs(abs(q.x) - w) * 5. + (q.y - h - w * 1.5)) * .2, h * .8 - q.y);
  return min(body, min(roof, side));
}
// An island with a town of spires on it, as a silhouette. q is relative to its middle.
float island(vec2 q, float s, float seed) {
  q /= s;
  float d = 9.;
  for (int i = 0; i < 7; i++) {
    float f = float(i) - 3., r = hash1(seed + f * 3.1), r2 = hash1(seed + f * 5.7 + 1.);
    d = min(d, spire(q - vec2(f * .26 + .1 * (r - .5), -.05), .045 + .05 * r2, (.75 - .15 * abs(f)) * (.35 + .9 * r)));
  }
  float under = -.85 * (1. - pow(abs(q.x) / 1.12, 1.6)) + .5 * (noise(vec2(q.x * 7. + seed, seed)) - .5) + .22 * (noise(vec2(q.x * 21., seed)) - .5);
  d = min(d, max(max(q.y, under - q.y), abs(q.x) - 1.12));
  return d * s;
}
vec3 sky(vec3 d) {
  float a = acos(clamp(dot(d, MOON), -1., 1.));
  // Gas, lit by the eclipse: denser and bluer near it, teal and violet farther out.
  vec3 q = d * 2.2 + vec3(3.1, 1.7, 5.3);
  vec3 w = vec3(fbm(q, 4), fbm(q + 9.2, 4), fbm(q + 17.7, 4)) - .5;
  float gas = fbm(q + 2.4 * w, 6), veil = fbm(q * 2.6 + 3. * w + 4., 5);
  float near = exp(-a * 1.7);
  vec3 c = vec3(.0012, .0018, .0045);
  c += vec3(.007, .026, .115) * smoothstep(.40, .78, gas) * (.6 + 4.2 * near);
  c += vec3(.040, .010, .100) * smoothstep(.50, .80, veil) * (.30 + 1.6 * near);
  c += vec3(.003, .046, .052) * smoothstep(.46, .76, fbm(q * 1.4 + 31. + 1.6 * w, 5)) * (.5 + .6 * smoothstep(-.1, .7, d.x));
  c *= .55 + .9 * smoothstep(.34, .60, fbm(q * 4.5 + 5. * w, 5));  // dark lanes
  // Stars.
  vec2 g = vec2(atan(d.x, d.y), d.z) * 95.;
  for (int k = 0; k < 2; k++) {
    vec2 i = floor(g), o = i + .2 + .6 * hash22(i); float h = hash21(i + 7.);
    if (h > .86) c += mix(vec3(.6, .75, 1.3), vec3(1.2, .95, .75), hash21(i)) * smoothstep(.055 + .075 * (h - .86) * 7., 0., length(g - o)) * pow((h - .86) * 7., 4.) * 3.5;
    g = g * 1.9 + 40.;
  }
  // The eclipse: a black disc, a thin burning rim, a corona of streamers.
  vec3 u = normalize(cross(MOON, vec3(0, 0, 1))), v = cross(u, MOON);
  float ang = atan(dot(d, v), dot(d, u));
  float ray = .55 + .9 * pow(noise(vec2(ang * 5.5, 1.)) * .6 + .4 * noise(vec2(ang * 15., 5.)), 1.6);
  float out_ = max(a - R, 0.);
  c += vec3(.62, .78, 1.45) * (2.4 * exp(-out_ * 70.) + .62 * ray * exp(-out_ * 17.) + .050 * exp(-out_ * 4.2)) * smoothstep(R - .002, R + .001, a);
  if (a < R) c = vec3(.003, .004, .009);
  c += vec3(1.5, 1.7, 2.2) * 2.6 * smoothstep(.0034, .0, abs(a - R - .0012));
  if (d.y < .05) return c;
  // Other ruins adrift, far away.
  vec2 e = vec2(d.x, d.z) / d.y;
  for (int k = 0; k < 4; k++) {
    vec4 I = k == 0 ? vec4(.452, .205, .058, 3.) : k == 1 ? vec4(-.17, .052, .040, 11.) : k == 2 ? vec4(.10, .16, .050, 23.) : vec4(-.52, .30, .030, 37.);
    float s = island(e - I.xy, I.z, I.w), in_ = smoothstep(.0008, -.0008, s);
    float air = .55 + .2 * float(k);
    vec3 dark = mix(vec3(.002, .003, .008), vec3(.008, .016, .050), air) * (1. + 1.2 * near);
    dark += vec3(.25, .36, .75) * .07 * smoothstep(-.004, .0, s) * smoothstep(.0, -.4, dot(normalize(e - I.xy + .0001), vec2(.95, .2)));  // rim toward the light
    c = mix(c, dark, in_);
  }
  return c;
}

// ---- the nave
float pointed(vec2 q, float w) { return q.y < 0. ? abs(q.x) - w : length(vec2(abs(q.x) + w, q.y)) - 2. * w; }
float rough(vec3 p) { return (fbm(p * 1.7, 4) - .5) * .07 + (noise(p * 9.) - .5) * .012; }

float pier(vec3 p) {
  float r = length(p.xy), b = max(r - 1.45, p.z - RIB - .4); if (b > .5) return b;
  float s = PI / 4., a = atan(p.y, p.x) + s * .5; a -= s * round(a / s);
  vec2 q = r * vec2(cos(a), sin(a));
  float d = smin(r - .45, length(q - vec2(.62, 0)) - .125, .02);
  d = min(d, r - .60 - .02 * cos(a * 8.) + 3. * abs(max(abs(p.z - 3.1) - .10, 0.)));  // a band around the shafts
  d = max(d, p.z - SPRING);
  // The capital, with two rows of buds, and the steps of the base.
  float up = clamp((p.z - 5.35) / .85, 0., 1.);
  float cap = max(r - .60 - .42 * up * up - .05 * abs(sin(a * 4. + PI * .5)) * sin(up * 9.), abs(p.z - 5.78) - .43) * .7;
  d = min(d, cap);
  d = min(d, max(max(abs(p.x), abs(p.y)) - 1.02, abs(p.z - 6.28) - .09));
  float oct = max(max(abs(p.x), abs(p.y)), (abs(p.x) + abs(p.y)) * .7071);
  d = min(d, max(oct - 1.16, p.z - .34)); d = min(d, max(oct - .98, p.z - .62));
  d = min(d, sdRod(vec2(r, p.z - .70), .80, .10, .08));
  return max(d, -p.z - .2);
}
float torn(float y, float k) { return 1.6 * (noise(vec2(y * .55, k)) - .5) + .9 * (noise(vec2(y * 1.7, k + 3.)) - .5) + .35 * (noise(vec2(y * 5., k + 6.)) - .5); }

vec2 nave(vec3 p) {
  float side = p.x < 0. ? 0. : 1.;
  float k = clamp(round((p.y - FIRST) / BAY), 0., LAST);
  vec3 q = vec3(abs(p.x) - AISLE, p.y - FIRST - k * BAY, p.z);
  vec2 res = vec2(pier(q), STONE);
  // Slender shafts carry the ribs, up the inner face of the wall.
  float up = max(length(q.xy - vec2(-.62, 0)) - .20, max(p.z - RIB - .1, 6. - p.z));
  up = min(up, max(length(vec2(abs(q.y) - .27, q.x + .55)) - .12, max(p.z - RIB - .1, 6. - p.z)));
  up = min(up, sdRod(vec2(length(q.xy - vec2(-.62, 0)), p.z - RIB), .40, .16, .05));
  res = best(res, up, STONE);
  // The wall over the arches. Its upper edge is torn, and here and there a whole bay has fallen.
  float m = clamp(floor((p.y - FIRST) / BAY), 0., LAST - 1.), mid = p.y - FIRST - (m + .5) * BAY;
  float h = hash1(m * 2.3 + side * 7.1 + 4.), top = mix(12.4, 17.5, h) + 2.2 * torn(p.y, side * 9.) - 3.4 * smoothstep(.62, .95, hash1(m + side * 3. + 9.)) * smoothstep(2.6, .4, abs(mid));
  if (m > 3.) top -= 2.2 * (m - 3.);
  float wall = max(abs(q.x) - .46, (p.z - top) * .55);
  wall = max(wall, max(FIRST - .9 - p.y, p.y - FIRST - LAST * BAY - .9));
  wall = max(wall, 6.3 - p.z);
  float arch = pointed(vec2(mid, p.z - 6.35), 2.9);
  wall = max(wall, -arch);
  // Windows above: a pair of lancets and a round one between their heads.
  float light = min(pointed(vec2(abs(mid) - .78, p.z - 13.1), .52), length(vec2(mid, p.z - 14.75)) - .50);
  if (p.z < 11.9) light = max(light, 11.9 - p.z);
  wall = max(wall, -light);
  res = best(res, wall * .8, STONE);
  // Mouldings around the arch.
  float ring = max(max(abs(arch + .02) - .13, abs(q.x) - .60), max(6.35 - p.z, (p.z - top) * .55)); ring = min(ring, max(max(abs(arch - .30) - .07, abs(q.x) - .53), max(6.35 - p.z, (p.z - top) * .55)));
  res = best(res, max(ring, max(FIRST - p.y, p.y - FIRST - LAST * BAY)) * .8, STONE);
  res = best(res, max(max(abs(p.z - 11.55) - .10, abs(q.x) - .60), max(max(FIRST - .9 - p.y, p.y - FIRST - LAST * BAY - .9), (p.z - top) * .55)), STONE);
  // The ribs of the lost vault, some whole, some broken off.
  float brk = hash1(k * 1.7 + 2.), reach = brk > .52 ? 9. : 2.2 + 5. * hash1(k * 3.3 + side * 5.);
  float arc = abs(length(vec2(abs(p.x) + AISLE, p.z - RIB)) - 2. * AISLE + .55);
  float rib = max(max(arc - .24, abs(q.y) - .22), RIB - p.z); rib = min(rib, max(max(arc - .10, abs(q.y) - .34), RIB - p.z));
  rib = max(rib, (AISLE - abs(p.x) - reach) * .8 + .3 * (noise(p * 3.) - .5));
  return best(res, rib, STONE);
}

// The floor: slabs of a chess board. Toward the void they come loose, tilt and sink.
vec2 slabs(vec3 p) {
  const float S = 1.45; vec2 c = floor(p.xy / S), f = (fract(p.xy / S) - .5) * S; float h = hash21(c + 11.), h2 = hash21(c + 47.);
  float loose = smoothstep(9.5, 27., p.y + 1.7 * (h2 - .5)) + .35 * smoothstep(1.8, .0, abs(p.x)) * smoothstep(7., 13., p.y);
  float border = .5 * S - max(abs(f.x), abs(f.y));
  if (p.z > 1.2) return vec2(p.z - .9, TILE);
  vec3 q = vec3(f, p.z); vec3 size = vec3(vec2(S * .492), .17);
  if (h < loose) {
    float fall = (h2 * h2 * 7. + .4) * loose;
    q.z += fall; q.xz *= rot((h - .3) * 1.6 * loose); q.yz *= rot((h2 - .5) * 1.8 * loose); size *= vec3(.80, .80, 1.);
    if (hash21(c + 5.) < loose - .62) return vec2(border + .06, TILE);
  } else q.z += .012 + .03 * h2;
  float d = sdBox(q + vec3(0, 0, size.z), size, .025);
  d += .035 * smoothstep(.35, .7, noise(p * 3.)) * smoothstep(.09, .0, border);
  return vec2(min(d * .8, border + .06), TILE);
}
// What the piers stand on where the floor is gone, and the crust under the slabs.
float crust(vec3 p) {
  float k = clamp(round((p.y - FIRST) / BAY), 0., LAST); vec3 q = vec3(abs(p.x) - AISLE, p.y - FIRST - k * BAY, p.z + .35);
  if (q.z > 1.) return q.z - .4;
  float r = length(q.xy) - 1.75 - .5 * (noise(q.xy * 1.6 + k) - .5);
  float d = max(r + max(-q.z, 0.) * (.42 + .3 * hash1(k)), q.z);
  float near = max(max(p.y - 9.5 - 1.6 * noise(vec2(p.x * .8, 3.)), p.z + .36), -(p.z + 3.4) - 1.4 * noise(p.xy * .7));
  d = min(d, near);
  d = (d + (fbm(q * 1.3 + k * 5., 4) - .5) * .8) * .5;
  // Never step over into the next pier's share.
  bool inside = p.y > FIRST && p.y < FIRST + LAST * BAY; return inside ? min(d, .5 * BAY - abs(q.y) + .3) : d;
}
// Rubble that hangs in the void between the piers and beyond.
float debris(vec3 p) {
  if (p.y < 15.1) return max(15.7 - p.y, .5);  // a cell begins there, so no rock is cut in two
  const vec3 S = vec3(4.6, 5.2, 4.2); vec3 c = floor(p / S), f = (fract(p / S) - .5) * S, h = hash33(c + 3.);
  float border = min(min(.5 * S.x - abs(f.x), .5 * S.y - abs(f.y)), .5 * S.z - abs(f.z)) + .10;
  if (h.x > .40 || abs(p.x) > 40. || p.z > 24.) return border;
  float r = .16 + .85 * h.y * h.y * h.y + .10 * h.z; vec3 q = f - (h.yzx - .5) * (S - 2.6 * r) * .8;
  q.xy *= rot(h.y * 6.); q.yz *= rot(h.z * 6.);
  float d = sdBox(q, r * vec3(1., .72, .55) * .85, r * .12);
  if (d < .5) d = smax(d, dot(q, normalize(h - .5)) - r * .42, .05) + (noise(q * 5. / r) - .5) * r * .16;
  return min(d * .75, border);
}
vec2 bowls(vec3 p, vec2 res) {
  vec3 q = vec3(abs(p.x), p.yz) - vec3(FIRE.xy, 0); float r = length(q.xy);
  float b = max(r - .75, q.z - 2.6); if (b > .4) return best(res, b, IRON);
  float s = 2. * PI / 3., a = atan(q.y, q.x) + .5; a -= s * round(a / s); vec2 g = r * vec2(cos(a), sin(a));
  float lean = .16 + .16 * pow(abs(q.z - 1.05) / 1.05, 2.);
  float legs = max(length(vec2(g.x - lean, g.y)) - .030, q.z - 1.95);
  legs = min(legs, length(vec2(r - .17, q.z - 1.05)) - .028); legs = min(legs, length(vec2(r - .27, q.z - .35)) - .02);
  res = best(res, legs * .8, IRON);
  float bowl = max(abs(length(vec3(q.xy, (q.z - 2.32) * 1.15)) - .46) - .022, q.z - 2.24);
  bowl = min(bowl, length(vec2(r - .475, q.z - 2.24)) - .035);
  float n = 2. * PI / 8., e = atan(q.y, q.x); e -= n * round(e / n); vec2 w = r * vec2(cos(e), sin(e));
  bowl = min(bowl, max(abs(w.x - .50 - .10 * (q.z - 2.24) * 3.) - .02, max(abs(w.y) - .035 * (1. - (q.z - 2.24) / .22), abs(q.z - 2.33) - .11)));
  res = best(res, bowl * .8, IRON);
  return best(res, max(r - .40, abs(q.z - 2.20) - .05) + .05 * (noise(q * 14.) - .5), ROCK);
}
// Banners on the two nearest pairs of piers.
float hem(vec2 q, float s) { return .34 + .5 * noise(vec2(q.x * 5. + s, s)) + .22 * noise(vec2(q.x * 19., s)); }
float banner(vec3 p) {
  float k = clamp(round((p.y - FIRST) / BAY), 0., 1.); vec3 q = vec3(p.x - sign(p.x) * AISLE, p.y - FIRST - k * BAY + .98, p.z - 3.55);
  if (abs(q.y) > .8) return abs(q.y) - .5;
  q.y += .05 * sin(q.x * 9. + 1.) + .05 * sin(q.z * 2.3 + q.x * 3.) * smoothstep(1.6, -1.5, q.z);
  float d = max(max(abs(q.y) - .012, abs(q.x) - .60), max(q.z - 1.60, -q.z - 1.75 + hem(q.xz, sign(p.x) + k * 2.)));
  return d * .75;
}
float rail(vec3 p) {
  float k = clamp(round((p.y - FIRST) / BAY), 0., 1.); vec3 q = vec3(abs(p.x) - AISLE, p.y - FIRST - k * BAY + .98, p.z - 5.17);
  float d = sdRod(vec2(length(q.yz), q.x), .032, .74, .01); return min(d, length(vec3(abs(q.x) - .77, q.yz)) - .065);
}
vec2 map(vec3 p) {
  vec2 res = slabs(p);
  vec2 n = nave(p); if (n.x < res.x) res = n;
  if (res.y == float(STONE) && res.x < .3) res.x += rough(p);
  res = best(res, crust(p), ROCK);
  res = best(res, debris(p), ROCK);
  if (p.y < 19.) { res = bowls(p, res); res = best(res, banner(p), CLOTH); res = best(res, rail(p), GOLD); }
  return res;
}
float march(vec3 o, vec3 d, float far, out int m) {
  float t = 0.; m = -1;
  for (int i = 0; i < 190; i++) {
    vec3 p = o + d * t;
    if (t > far || (p.z > 24. && d.z > 0.) || p.z < -26. || p.y > 95.) return -1.;
    vec2 r = map(p); if (r.x < .0012 + .0006 * t) { m = int(r.y + .5); return t; }
    t += r.x;
  }
  return -1.;
}
vec3 normalAt(vec3 p, float e) {
  vec2 k = vec2(e, -e);
  return normalize(k.xyy * map(p + k.xyy).x + k.yyx * map(p + k.yyx).x + k.yxy * map(p + k.yxy).x + k.xxx * map(p + k.xxx).x);
}
float pawn2(vec2 q) {  // the crest: a pawn
  float d = length(q - vec2(0, .20)) - .105;
  d = min(d, max(abs(q.x) - .115, abs(q.y - .075) - .018));
  d = min(d, max(abs(q.x) - .045 - .16 * pow(clamp((.06 - q.y) / .30, 0., 1.), 2.2), abs(q.y + .09) - .16));
  return min(d, max(abs(q.x) - .20, abs(q.y + .275) - .035));
}
void surface(vec3 p, int m, inout vec3 n, out vec3 al, out float gloss, out float blur) {
  gloss = .04; blur = .35;
  if (m == STONE) {
    float v = fbm(p * vec3(.9, .9, .5), 5); al = mix(vec3(.105, .098, .095), vec3(.34, .315, .285), smoothstep(.25, .75, v));
    float row = floor(p.z / .62), joint = min(abs(fract(p.z / .62) - .5), 1.); joint = smoothstep(.485, .497, joint);
    float jy = abs(fract((p.y + p.x) / 1.15 + .5 * mod(row, 2.)) - .5); joint = max(joint, smoothstep(.490, .498, jy));
    al *= 1. - .65 * joint; al *= .70 + .6 * hash21(vec2(row, floor((p.y + p.x) / 1.15 + .5 * mod(row, 2.))) + 3.) * .5 + .15;
    al *= mix(.45, 1., smoothstep(.0, 1.5, p.z));  // soot and damp near the ground
    vec3 g = p * 7.; n = normalize(n + (vec3(noise(g), noise(g + 7.), noise(g + 13.)) - .5) * .5);
  } else if (m == TILE) {
    vec2 c = floor(p.xy / 1.45); bool dark = mod(c.x + c.y, 2.) < .5; float v = fbm(p * 2.1, 5);
    al = dark ? mix(vec3(.030, .032, .038), vec3(.085, .080, .078), v) : mix(vec3(.24, .20, .15), vec3(.60, .52, .40), v);
    float crack = abs(fbm(p.xy * .9 + 4., 5) - .5); al *= .35 + .65 * smoothstep(.0, .012, crack);
    gloss = dark ? .11 : .07; blur = .16 + .3 * v; n = normalize(n + (vec3(noise(p * 6.), noise(p * 6. + 7.), .5) - .5) * .12);
  } else if (m == ROCK) { al = mix(vec3(.045, .046, .055), vec3(.17, .16, .16), fbm(p * 1.8, 4)); }
  else if (m == IRON) { al = vec3(.055, .048, .045); gloss = .35; blur = .30; }
  else if (m == GOLD) { al = vec3(.55, .32, .09); gloss = .6; blur = .25; }
  else {
    float k = clamp(round((p.y - FIRST) / BAY), 0., 1.); vec2 q = vec2(p.x - sign(p.x) * AISLE, p.z - 3.55);
    al = mix(vec3(.085, .007, .010), vec3(.205, .014, .015), fbm(vec3(q * vec2(9., 2.), k), 4)) * (.75 + .5 * noise(vec2(q.x * 160., q.y * 30.)));
    float gold = max(smoothstep(.012, .0, pawn2((q - vec2(0, .40)) / 1.35) * 1.35), smoothstep(.012, .004, abs(abs(q.x) - .52)));
    gold = max(gold, smoothstep(.022, .012, abs(q.y - 1.40)));
    gold *= smoothstep(.22, .42, noise(q * 24.) * .6 + .4 * noise(q * 7.));
    al = mix(al, vec3(.52, .32, .10), gold);
  }
}
// Without sparks: still ones would hang among those that rise in the app (embers.webp).
vec3 flame(vec3 o, vec3 d, float tmax) {
  vec3 sum = vec3(0);
  for (int s = -1; s <= 1; s += 2) {
    float t = (FIRE.y - o.y) / d.y; if (t < .05 || (tmax > 0. && t > tmax + .35)) continue;
    vec3 p = o + d * t; vec2 q = vec2(p.x - float(s) * FIRE.x, p.z - 2.18); if (abs(q.x) > .9 || q.y < -.1 || q.y > 1.9) continue;
    float seed = float(s) * 5.;
    q.x += (.10 + .16 * q.y) * (fbm(vec2(q.x * 1.6 + seed, q.y * 1.9 - seed), 4) - .5) * 2.4;
    float h = q.y / 1.35, w = .37 * pow(max(1. - h, 0.), .75) * (.55 + .8 * smoothstep(-.05, .22, h));
    float lick = fbm(vec2(q.x * 7. + seed, q.y * 2.3), 4);
    float body = smoothstep(.0, .22, w - abs(q.x) - .22 * (1. - lick) * h * 1.6) * smoothstep(1.02, .35, h + .5 * (lick - .5));
    sum += (vec3(1.9, .36, .035) * body + vec3(2.6, 1.55, .42) * pow(body, 5.) * (1.05 - h)) * (1. - .30 * h);
  }
  return sum;
}
vec4 render(vec2 px) {
  vec2 uv = (px - iResolution * vec2(.5, .40)) / iResolution.x;
  vec3 o = vec3(0, 0, EYE), d = normalize(vec3(uv.x * 1.2, 1., uv.y * 1.2)), sum = vec3(0), thr = vec3(1);
  for (int b = 0; b < 4; b++) {
    int m; float t = march(o, d, 110., m); int m2;
    if (b < 2) sum += thr * flame(o, d, t);
    if (b == 0) {
      // Haze in the nave: one sample of the light it scatters along the ray.
      float far = t < 0. ? 48. : min(t, 48.), s = far * rnd(); vec3 p = o + d * s;
      float dens = .0042 * (.55 + .9 * fbm(p * vec3(.16, .16, .3) + 3., 3)) * far * exp(-s * .012);
      float c = dot(d, MOON), phase = .08 + .34 * pow(max(c, 0.), 7.);
      if (c > cos(R)) phase = .0;  // or the haze would fill the black disc
      if (march(p, coneDir(MOON, .012), 60., m2) < 0.) sum += dens * phase * MOON_COLOR * .42;
      for (int k = -1; k <= 1; k += 2) { vec3 l = vec3(float(k) * FIRE.x, FIRE.yz) - p; sum += dens * FIRE_COLOR * .055 / (dot(l, l) + .35); }
    }
    if (t < 0.) { sum += thr * sky(d) * (b == 0 ? 1. : 1.6); break; }
    vec3 p = o + d * t, n = normalAt(p, max(.003, .0006 * t)), al; float gloss, blur; if (dot(n, d) > 0.) n = -n;
    surface(p, m, n, al, gloss, blur);
    if (b == 0) { float air = 1. - exp(-max(t - 14., 0.) * .012); sum += thr * air * vec3(.0030, .0065, .021); thr *= 1. - air; }
    vec3 q = p + n * (.006 + .0008 * t);
    if (m == ROCK && abs(abs(p.x) - FIRE.x) < .45 && abs(p.y - FIRE.y) < .45 && p.z > 2.) { sum += thr * vec3(3.2, .55, .06) * smoothstep(.45, .7, noise(p * 17.)); }
    if (rnd() < gloss + (1. - gloss) * .5 * pow(1. - clamp(dot(-d, n), 0., 1.), 5.)) { if (m == IRON || m == GOLD) thr *= m == GOLD ? vec3(1., .66, .26) : vec3(.6); o = q; d = normalize(reflect(d, n) + blur * cosineDir(n)); if (dot(d, n) < 0.) d = reflect(d, n); continue; }
    vec3 l = coneDir(MOON, .03); float nl = dot(n, l); if (m == CLOTH) nl = abs(nl) * .6;
    if (nl > 0. && march(q, l, 90., m2) < 0.) sum += thr * al * MOON_COLOR * nl;
    float s = rnd() < .5 ? -1. : 1.; if (abs(p.x) > 1.5 && rnd() < .8) s = sign(p.x);
    float pick = abs(p.x) > 1.5 ? (s == sign(p.x) ? .9 : .1) : .5;
    vec3 f = vec3(s * FIRE.x, FIRE.yz) + (vec3(rnd(), rnd(), rnd()) - .5) * vec3(.4, .4, .7) + vec3(0, 0, .25) - q; float r2 = dot(f, f); f /= sqrt(r2);
    if (dot(n, f) > 0. && march(q, f, sqrt(r2) - .55, m2) < 0.) sum += thr * al * FIRE_COLOR * dot(n, f) / (r2 + .12) / pick;
    thr *= al; o = q; d = cosineDir(n);
  }
  return vec4(min(sum, vec3(3.2)), 1);
}
