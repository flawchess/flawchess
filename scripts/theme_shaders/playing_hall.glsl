// The page of Chess Clock: a playing hall at dusk, minutes before the round. Every board stands in the
// pool of its own lamp, all clocks are set, and the floor is polished stone. Tall windows on both sides
// hold the last blue light. What is worth seeing is on both sides, because the middle is behind the
// page's content. Meters; y runs away from the viewer.
//   TURN 1..4: only the lit display of one side (1 white, 2 black: the nearest table; 3, 4: the next), as
//   coverage in the alpha channel, for the covers that ThemeMotion fades over the picture.
#include "common.glsl"
#include "staunton.glsl"
const int FLOOR = 0, CLOTH = 1, BOARD = 2, WHITE = 3, BLACK = 4, CLOCK = 5, SCREEN = 6, SHADE = 7, METAL = 8, WALL = 9, GLASS = 10, CHAIR = 11, BULB = 12, KEY = 13;
const float EYE = 1.80, ROWS = 3.5, ROW0 = 2.30, PLACE = 1.75, TABLE = .74, HALF_W = .46;
const float WALL_X = 9.4, TALL = 8.4, BAY = 4.7, LAMP_Z = 2.16, END = 58.;
const vec3 LAMP_COLOR = vec3(1., .72, .42) * 11., DUSK = vec3(.16, .44, .68);

vec2 best(vec2 a, float d, int m) { return d < a.x ? vec2(d, m) : a; }
// Which table row (0..2) and place, and the point relative to the middle of that board on the table.
vec3 atPlace(vec3 p, out float row, out float place) {
  row = clamp(round((abs(p.x) - ROW0) / ROWS), 0., 1.); place = clamp(round((p.y - 4.1) / PLACE), 0., 27.);
  return vec3(abs(p.x) - ROW0 - row * ROWS, p.y - 4.1 - place * PLACE, p.z - TABLE);
}
const float SQ = .057;
float men(vec3 q, out int mat) {
  // The players sit across the table's width, so the ranks run along x.
  mat = q.x < 0. ? WHITE : BLACK; vec2 g = q.xy / SQ;
  float aside = max(abs(q.x), abs(q.y)) - SQ * 4., over = q.z - .125; if (aside > .02 || over > .02) return length(max(vec2(aside, over), 0.)) + .004;
  vec2 c = clamp(floor(g.yx), -4., 3.); float rank = c.y < 0. ? c.y + 4. : 3. - c.y;  // 0 the back rank, 1 the pawns
  vec3 l = vec3(q.xy - (c.yx + .5) * SQ, q.z - .012);
  float edge = max(.5 * SQ - max(abs(l.x), abs(l.y)), 0.);
  if (rank > 1.5) return min(edge + .012, 9.);
  if (rank > .5) return min(pawn(l / .100) * .100, edge + .012);
  float f = min(c.x + 4., 3. - c.x), h = f < .5 ? .070 : f < 1.5 ? .082 : f < 2.5 ? .090 : c.x < 0. ? .102 : .112;
  float d; if (f > .5 && f < 1.5) { vec3 k = l / .105; if (q.x > 0.) k.x = -k.x; d = knight(k) * .105; } else {
    d = king(l / h) * h; if (f < .5) d = min(d, sdRod(vec2(length(l.xy), l.z - .030), .0125, .030, .002)); }
  return min(d, edge + .012);
}
vec2 table(vec3 p) {
  float row, place; vec3 q = atPlace(p, row, place); vec2 res = vec2(9, 0);
  float along = max(4.1 - .9 - p.y, p.y - 4.1 - 27.5 * PLACE);
  // The cloth hangs down in soft folds.
  float fold = .016 * sin(p.y * 13. + 2. * sin(p.y * 3.1)) * smoothstep(.0, -.5, q.z);
  float d = max(max(abs(q.x) - HALF_W - fold - .03 * smoothstep(.0, -.7, q.z), q.z), -q.z - .70); d = max(d, along);
  res = best(res, d, CLOTH); if (d > .7) return res;
  res = best(res, sdBox(q - vec3(0, 0, .004), vec3(.265, .265, .006), .002), BOARD);
  int m; d = men(q, m); res = best(res, d, m);
  // The clock beside the board, its face toward the viewer.
  vec3 k = q - vec3(0, .43, 0); float lean = .35; vec3 c = k - vec3(0, 0, .050); c.yz *= rot(-lean);
  res = best(res, sdBox(c, vec3(.112, .022, .050), .010), CLOCK);
  res = best(res, sdBox(k - vec3(0, .030, .022), vec3(.112, .045, .022), .010), CLOCK);
  res = best(res, sdBox(c - vec3(0, -.0235, .004), vec3(.090, .0012, .030), .001), SCREEN);
  res = best(res, sdBox(k - vec3(0, .022, .112), vec3(.100, .012, .006), .004), KEY);
  // Score sheet and pen on each side.
  res = best(res, sdBox(vec3(abs(q.x) - .36, q.y - .02, q.z - .002), vec3(.052, .105, .0015), .001), KEY);
  return res;
}
float chairs(vec3 p) {
  float row, place; vec3 q = atPlace(p, row, place); q.x = abs(q.x) - .80; if (p.y > 40.) return max(q.x - .4, .5);
  float b = sdBox(q - vec3(0, 0, -.25), vec3(.27, .27, .52), 0.); if (b > .3) return b + .02;
  float d = sdBox(q - vec3(0, 0, -.27), vec3(.21, .22, .030), .025);
  vec3 k = q - vec3(.225, 0, .02); k.xz *= rot(.12); d = min(d, sdBox(k, vec3(.016, .20, .19), .014));
  vec3 l = vec3(abs(q.x) - .19, abs(q.y) - .19, q.z + .52); d = min(d, sdRod(vec2(length(l.xy), l.z), .011, .24, .002));
  return d;
}
vec2 lamps(vec3 p) {
  float row, place; vec3 q = atPlace(p, row, place); q.z = p.z - LAMP_Z; q.y -= .06;
  float r = length(q.xy); if (q.z < -.35) return vec2(-q.z - .2, SHADE);
  float R = .045 + .20 * pow(clamp((.16 - q.z) / .30, 0., 1.), .8);
  vec2 res = vec2(max(abs(r - R) - .004, abs(q.z - .01) - .15) * .7, SHADE);
  res = best(res, sdRod(vec2(r, q.z - .19), .030, .035, .008), METAL);
  res = best(res, max(r - .0045, .2 - q.z), METAL);
  return best(res, length(q - vec3(0, 0, -.045)) - .052, BULB);
}
float opening(vec2 q) { return q.y > 5.4 ? length(vec2(q.x, q.y - 5.4)) - 1.62 : max(abs(q.x) - 1.62, .95 - q.y); }
vec2 room(vec3 p) {
  vec2 res = vec2(p.z, FLOOR);
  float w = WALL_X - abs(p.x), mid = (fract(p.y / BAY) - .5) * BAY, o = opening(vec2(mid, p.z));
  float wall = max(w, -max(o, -.6 - w)); res = best(res, wall * .9, WALL);
  res = best(res, w + .55, GLASS);
  res = best(res, max(abs(o - .06) - .07, w - .07), WALL);
  float bar = min(abs(mid), min(abs(abs(mid) - .68), min(abs(p.z - 5.4), abs(fract(p.z / 1.3) - .5) * 1.3))) - .022; bar = max(max(bar, o), abs(w + .25) - .03);
  res = best(res, bar, METAL);
  // Pilasters between the windows, a cornice, and the beams of the ceiling.
  float e = (fract(p.y / BAY + .5) - .5) * BAY; res = best(res, sdBox2(vec2(e, w), vec2(.34, .16), .03), WALL);
  res = best(res, sdBox2(vec2(w, p.z - TALL + .25), vec2(.42, .16), .05), WALL);
  res = best(res, TALL - p.z, WALL);
  res = best(res, sdBox2(vec2(e, p.z - TALL + .1), vec2(.22, .34), .03), WALL);
  return best(res, END - p.y, WALL);
}
vec2 map(vec3 p) {
  vec2 res = room(p);
  if (p.z < 1.25) { vec2 t = table(p); if (t.x < res.x) res = t; res = best(res, chairs(p), CHAIR); } else res.x = min(res.x, max(p.z - 1.05, .12));
  if (p.z > 1.55) { vec2 l = lamps(p); if (l.x < res.x) res = l; }
  return res;
}
float march(vec3 o, vec3 d, float far, out int m) {
  float t = 0.; m = -1;
  for (int i = 0; i < 230; i++) {
    vec2 r = map(o + d * t); if (r.x < .0004 + .00035 * t) { m = int(r.y + .5); return t; }
    t += r.x; if (t > far) return -1.;
  }
  return t;
}
vec3 normalAt(vec3 p, float e) {
  vec2 k = vec2(e, -e);
  return normalize(k.xyy * map(p + k.xyy).x + k.yyx * map(p + k.yyx).x + k.yxy * map(p + k.yxy).x + k.xxx * map(p + k.xxx).x);
}
// The city behind the windows: a band of dusk over dark roofs, with lit rooms.
vec3 outside(vec3 d) {
  float e = d.z / max(length(d.xy), .001), a = atan(d.y, d.x) * 9.;
  vec3 c = mix(vec3(1.10, .42, .20), vec3(.18, .40, .62), smoothstep(.0, .22, e)); c = mix(c, vec3(.040, .13, .27), smoothstep(.16, .85, e));
  c *= .8 + .5 * fbm(vec2(a * .5, e * 9.), 4);
  float roof = .045 + .10 * hash1(floor(a * 1.7)) * step(.35, hash1(floor(a * 1.7) + 5.)) + .03 * hash1(floor(a * 5.));
  if (e < roof) { vec2 g = vec2(a * 9., e * 90.); c = vec3(.012, .026, .040); if (hash21(floor(g)) > .74 && max(abs(fract(g.x) - .5), abs(fract(g.y) - .5)) < .34) c = mix(vec3(1.3, .72, .28), vec3(.6, .9, 1.), step(.8, hash21(floor(g) + 9.))) * .9; }
  return c;
}
// Seven segments. q runs over one digit cell, 0..1.
float digit(vec2 q, int n) {
  int mask[10] = int[10](63, 6, 91, 79, 102, 109, 125, 7, 127, 111); int m = mask[n]; float d = 9.; q = (q - .5) * vec2(1., 1.9); q.x -= q.y * .07;
  vec2 S[7] = vec2[7](vec2(0, .74), vec2(.36, .37), vec2(.36, -.37), vec2(0, -.74), vec2(-.36, -.37), vec2(-.36, .37), vec2(0, 0));
  for (int i = 0; i < 7; i++) if ((m >> i & 1) == 1) { bool flat_ = i == 0 || i == 3 || i == 6; vec2 h = flat_ ? vec2(.26, .075) : vec2(.075, .28); vec2 e = abs(q - S[i]) - h; d = min(d, max(e.x, e.y)); }
  return d;
}
vec3 screen(vec3 q, float place, float row) {
  vec2 u = vec2(q.x / .090, (q.z - .004) / .030);  // -1..1
  float ink = 9.; vec2 g = vec2(abs(u.x) - .5, u.y);
  // 1:30 on both sides: the round has not begun.
  float x = (u.x < 0. ? u.x + .5 : u.x - .5) / .34; int n[3] = int[3](1, 3, 0);
  for (int i = 0; i < 3; i++) { vec2 c = vec2((x + (i > 0 ? .92 : 1.24) - float(i) * .72) / .56 , u.y * .5 / .72 + .5); if (c.x > -.1 && c.x < 1.1) ink = min(ink, digit(c, n[i])); }
  ink = min(ink, max(abs(x + .36) - .05, abs(abs(u.y) - .24) - .09)); ink = min(ink, abs(u.x) - .008);
  return mix(vec3(.030, .060, .052), vec3(.52, .80, .52), smoothstep(-.02, .06, ink)) * (1.10 - .15 * u.y);
}
void surface(vec3 p, int m, inout vec3 n, out vec3 al, out vec3 glow, out float gloss, out float blur) {
  gloss = .04; blur = .3; glow = vec3(0); float row, place; vec3 q = atPlace(p, row, place);
  if (m == FLOOR) {
    vec2 c = floor(p.xy / 1.1), f = abs(fract(p.xy / 1.1) - .5); float v = fbm(p.xy * 1.4 + 9. * hash21(c), 5), vein = smoothstep(.030, .0, abs(fbm(p.xy * .8 + 5. * hash21(c + 3.), 5) - .5));
    al = mix(vec3(.020, .060, .066), vec3(.050, .120, .125), v) + vein * vec3(.05, .09, .085); al *= mix(.4, 1., smoothstep(.498, .490, max(f.x, f.y)));
    gloss = .20; blur = .016 + .025 * v;
  } else if (m == CLOTH) { al = vec3(.026, .150, .152) * (.8 + .4 * noise(p * 260.)); if (q.z > -.01 && abs(abs(q.x) - HALF_W + .045) < .006) al = vec3(.50, .40, .20); gloss = .02; blur = .6; }
  else if (m == BOARD) { vec2 c = floor(q.xy / SQ); bool dark = mod(c.x + c.y, 2.) < .5, in_ = max(abs(q.x), abs(q.y)) < SQ * 4.; al = !in_ ? vec3(.06, .19, .20) : dark ? vec3(.075, .215, .225) : vec3(.66, .72, .60); gloss = .05; blur = .2; }
  else if (m == WHITE) { al = vec3(.74, .66, .47); gloss = .06; blur = .12; }
  else if (m == BLACK) { al = vec3(.030, .024, .022); gloss = .07; blur = .10; }
  else if (m == CLOCK) { al = vec3(.030, .185, .200); gloss = .06; blur = .16; }
  else if (m == KEY) { al = vec3(.68, .69, .62); gloss = .04; }
  else if (m == SCREEN) { vec3 k = q - vec3(0, .43, .050); k.yz *= rot(-.35); al = vec3(.05); glow = screen(vec3(k.x * sign(p.x), k.yz), place, row) * 1.35; gloss = .05; blur = .02; }
  else if (m == SHADE) { bool in_ = dot(n.xy, q.xy) < 0.; al = in_ ? vec3(.80, .74, .62) : vec3(.018, .100, .092); gloss = in_ ? .02 : .10; blur = .10; }
  else if (m == METAL) { al = vec3(.20, .145, .07); gloss = .35; blur = .2; }
  else if (m == BULB) { al = vec3(0); glow = vec3(3.6, 2.75, 1.65); }
  else if (m == CHAIR) { al = vec3(.095, .040, .020); gloss = .08; blur = .2; }
  else { // walls: green panels below, plaster above
    float v = fbm(p * 1.3, 4); al = mix(vec3(.050, .125, .130), vec3(.085, .175, .175), v); float e = abs(fract(p.z / 1.05) - .5), g = abs(fract((abs(p.x) > WALL_X - 1. ? p.y : p.x) / 1.3) - .5);
    if (p.z < 3.0) { al = vec3(.085, .042, .022) * (.7 + .6 * fbm(p * vec3(2., 2., 14.), 4)); al *= mix(.45, 1., smoothstep(.485, .470, max(e, g))); gloss = .06; blur = .12; }
  }
}
vec4 render(vec2 px) {
  vec2 uv = (px - iResolution * vec2(.5, .47)) / iResolution.x;
  vec3 o = vec3(0, -.2, EYE), d = normalize(vec3(uv.x * 1.22, 1., uv.y * 1.22 - .060)), sum = vec3(0), thr = vec3(1); bool seen = true;  // or the lamps and windows, which light every point directly, would count twice
#ifndef TURN
  float an = 2. * PI * rnd(), lens = .012 * sqrt(rnd()); vec3 focus = o + d * (5.2 / d.y); o += vec3(cos(an), 0, sin(an)) * lens; d = normalize(focus - o);
#endif
  for (int b = 0; b < 5; b++) {
    int m; float t = march(o, d, 90., m); vec3 p = o + d * (t < 0. ? 90. : t);
#ifdef TURN
    float r0, p0; vec3 q0 = atPlace(p, r0, p0); bool lit = m == SCREEN && r0 < .5 && p0 == (TURN < 3 ? 0. : 1.) && (q0.x < 0. == (TURN == 1 || TURN == 3));
    return vec4(0, 0, 0, lit ? 1. : 0.);
#endif
    if (b == 0) {
      // Haze: the cones of light under the lamps, and the blue that falls in through the windows.
      float far = min(t < 0. ? 90. : t, 34.), s = far * rnd(); vec3 h = o + d * s; float row, place; vec3 q = atPlace(h, row, place); q.y -= .06;
      float down = LAMP_Z - h.z, r = length(q.xy), dens = far * .020 * exp(-s * .035) * (.6 + .8 * fbm(h * 1.1, 3));
      if (down > .06 && h.z > .74) sum += dens * LAMP_COLOR * .20 * smoothstep(.16 + .74 * down, .02 + .40 * down, r) / (.30 + down * down);
      float win = smoothstep(2.6, 8.8, abs(h.x)) * (.45 + .55 * smoothstep(1.9, .5, abs((fract((h.y - .25 * (WALL_X - abs(h.x))) / BAY) - .5) * BAY))) * smoothstep(.0, 2.5, h.z);
      sum += dens * DUSK * .95 * win;
    }
    if (t < 0.) break;
    if (m == GLASS) { if (seen) sum += thr * outside(d) * 1.15; break; }
    vec3 n = normalAt(p, max(.0006, .0004 * t)), al, glow; float gloss, blur; if (dot(n, d) > 0.) n = -n;
    surface(p, m, n, al, glow, gloss, blur); if (m == BULB) { if (seen) sum += thr * glow; break; } sum += thr * glow;
    if (b == 0) { float air = 1. - exp(-t * .016); sum += thr * air * vec3(.012, .036, .046); thr *= 1. - air; }
    vec3 q = p + n * (.0012 + .0004 * t);
    float f = gloss + (1. - gloss) * pow(1. - clamp(dot(-d, n), 0., 1.), 5.);
    if (rnd() < f) { if (m == METAL) thr *= vec3(1., .72, .36); seen = true; o = q; d = normalize(reflect(d, n) + blur * cosineDir(n)); if (dot(d, n) < 0.) d = reflect(d, n); continue; }
    // The lamps nearest to this point, one of them at random.
    float row, place; atPlace(p, row, place); float k = clamp(place + floor(rnd() * 3.) - 1., 0., 27.), r2 = rnd() < .75 ? row : clamp(row + (rnd() < .5 ? -1. : 1.), 0., 1.);
    vec3 L = vec3(sign(p.x) * (ROW0 + r2 * ROWS), 4.1 + k * PLACE + .06, LAMP_Z - .06) + (vec3(rnd(), rnd(), rnd()) - .5) * .09 - q; float dd = dot(L, L); L /= sqrt(dd); int m2;
    float cone = smoothstep(.30, .66, L.z);
    if (cone > 0. && dot(n, L) > 0.) { float s = march(q, L, sqrt(dd) - .10, m2); if (s < 0.) sum += thr * al * LAMP_COLOR * cone * dot(n, L) / (dd + .02) * 3. * (r2 == row ? 1.34 : 2.) * .42; }
    // The windows, as one soft light from the side.
    float side = rnd() < .5 ? -1. : 1., wy = (floor(p.y / BAY + (rnd() - .5) * 3.) + .5) * BAY; vec3 W = vec3(side * WALL_X, wy + (rnd() - .5) * 2.4, 1.2 + 5.6 * rnd()) - q; dd = dot(W, W); W /= sqrt(dd);
    if (dot(n, W) > 0. && march(q, W, sqrt(dd) - .7, m2) < 0.) sum += thr * al * DUSK * 34. * dot(n, W) * abs(W.x) / (dd + 6.);
    thr *= al; o = q; d = cosineDir(n); seen = false;
  }
  return vec4(min(sum, vec3(3.6)), 1);
}
