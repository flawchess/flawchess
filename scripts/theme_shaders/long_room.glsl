// The page of the Steampunk Library: the long room of a library at night. Bookcases stand on both sides
// like the teeth of a comb, so one looks into every alcove; above them a gallery under an iron vault. The
// great clock hangs between the galleries, all gears, gauges and steam. Lamps with glowing filaments, copper
// pipes, and chessmen of marble where other libraries have their busts: White on the left, Black on the
// right. The middle is behind the page's content, except on a phone. Meters; y runs away from the viewer.
#include "common.glsl"
#include "staunton.glsl"
const int FLOOR = 0, WOOD = 1, BOOK = 2, BRASS = 3, COPPER = 4, IRON = 5, MARBLE = 6, GLOBE = 7, DIAL = 8, WALL = 9, NIGHTFALL = 10, PLINTH = 11, RED = 12, NUMERAL = 13, HEARTH = 14;
const float EYE = 1.75, BAY = 3.3, FIRST = 5.5, LAST = 11., AISLE = 2.75, DEPTH = 7.2, HALF = .40, LOW = 4.25;
const float SHELF = .43, FOOT = .36, GROUP = .52, UPPER = 3.75, BACK = 5.4, SPRING = 7.5, END = 47.;
const vec3 LAMP_AT = vec3(2.20, 0., 2.98), LAMP_COLOR = vec3(1., .60, .27) * 7.5, NIGHT = vec3(.13, .24, .48);
const vec3 CLOCK_AT = vec3(0, 23.65, 5.65);  // its hub, halfway between two bookcases

vec2 best(vec2 a, float d, int m) { return d < a.x ? vec2(d, m) : a; }
// Number -1 is out of the picture; its lamp lights the first case that is seen.
float bay(float y) { return clamp(round((y - FIRST) / BAY), -1., LAST); }

// ---- books: every GROUP of a shelf holds a set, bound alike, of 6 to 12 volumes
struct Shelf { vec2 id; float n, i, tall, front, u, v, h; bool none; };
Shelf shelfAt(float u, float v, float seed) {
  Shelf s; float row = floor(v / SHELF), g = floor(u / GROUP); s.id = vec2(g + 57. * seed, row + 13. * seed);
  float h = hash21(s.id), h2 = hash21(s.id + 31.7); s.h = h; s.n = 6. + floor(6.9 * h2);
  float w = GROUP / s.n, x = u - g * GROUP; s.i = clamp(floor(x / w), 0., s.n - 1.);
  float own = hash21(s.id * 7.3 + s.i), set_ = step(.36, h);  // a set of equal volumes, or a mixed lot
  s.tall = SHELF * mix(.52 + .34 * own, .60 + .24 * h2 + .012 * own, set_); s.front = .335 + mix(.030 * own, .006 * own, set_);
  s.u = x - (s.i + .5) * w; s.v = v - row * SHELF; s.none = hash21(s.id + 77. + floor(s.i / 3.)) > .93;
  return s;
}
// A bookcase: x along it from 0, l across, z up from its foot. `len`, `tall`: its size.
vec2 bookcase(vec3 p, float len, float tall, float seed) {
  float box = max(max(-p.x, p.x - len), max(abs(p.y) - HALF - .03, max(-p.z, p.z - tall))); if (box > .25) return vec2(box, WOOD);
  float w = abs(p.y); seed += step(0., p.y) * 5.;
  vec2 res = vec2(max(max(w - .14, max(-p.x, p.x - len)), max(-p.z, p.z - tall)), WOOD);
  float v = p.z - .02, near = abs(v - SHELF * round(v / SHELF));
  float d = max(max(near - .017, w - .385), max(-p.x, p.x - len));
  float post = abs(p.x - 1.56 * round(p.x / 1.56)); d = min(d, max(max(post - .028, w - .395), p.z - tall));
  d = min(d, max(max(p.z - .02, -p.z), max(w - .41, p.x - len))); d = min(d, max(abs(p.z - tall + .05) - .07, max(w - .43, max(-p.x, p.x - len))));
  res = best(res, max(d, p.z - tall - .03), WOOD);
  if (p.z < tall - .1) {
    Shelf s = shelfAt(p.x, v, seed); float b = GROUP / s.n;
    d = s.none ? 9. : sdBox(vec3(s.u, w - s.front * .5, s.v - .017 - s.tall * .5), vec3(b * .475, s.front * .5, s.tall * .5), min(.012, b * .2));
    d = max(d, max(.03 - p.x, p.x - len + .03));
    res = best(res, min(d, .5 * b - abs(s.u) + .012), BOOK);
  }
  res.x *= .8; return res;
}
// A gear in the plane q, one tooth in the direction `turn`; the size of its teeth is `m` (pitch radius / teeth * 2).
float gear(vec2 q, float teeth, float m, float turn) {
  return (length(q) - .5 * teeth * m - .42 * m * clamp(1.9 * cos(teeth * (atan(q.y, q.x) - turn)), -1., 1.)) * .7;
}
// ---- a lamp: a bulb in a brass cage, on a copper pipe from the wall; 0 is the bulb, the wall at x = .55
const float WALL_X = .55, PIPE_Z = -.40;
float bulb(vec3 p) { return smin(length(p - vec3(0, 0, .035)) - .100, sdRod(vec2(length(p.xy), p.z + .09), .046, .06, .01), .09); }
vec2 lamp(vec3 p) {
  float b = sdBox(p - vec3(.22, 0, -.16), vec3(.40, .17, .52), 0.); if (b > .12) return vec2(b, BRASS);
  float l = length(p.xy), a = atan(p.y, p.x), s = PI / 3.; a -= s * floor(a / s) + .5 * s; vec2 f = l * vec2(cos(a), sin(a));
  vec2 res = vec2(bulb(p), GLOBE);
  // The cage: six ribs, two hoops, a cap with cooling fins.
  float d = max(length(vec2(length(vec2(f.x, (p.z - .03) * .86)) - .142, f.y)) - .0065, abs(p.z - .03) - .155) * .9;
  d = min(d, length(vec2(l - .142, p.z - .03)) - .008); d = min(d, length(vec2(l - .108, p.z + .075)) - .006);
  float fin = p.z - .195; fin -= .026 * clamp(round(fin / .026), 0., 3.); d = min(d, sdRod(vec2(l, fin), .072 - .012 * (p.z - .195) / .026, .007, .003));
  d = min(d, sdRod(vec2(l, p.z - .235), .030, .05, .005)); d = min(d, length(p - vec3(0, 0, .305)) - .022);
  // The socket: a ribbed collar and a gear, then a coil around the stem.
  d = min(d, sdRod(vec2(l, p.z + .150), .066 + .004 * cos(p.z * 480.), .032, .006));
  d = min(d, max(gear(p.xy, 14., .0125, 0.), abs(p.z + .200) - .012)); d = min(d, sdRod(vec2(l, p.z + .345), .038, .016, .005));
  d = min(d, length(p - vec3(0, 0, PIPE_Z)) - .040);
  // Unions on the pipe, and the wall plate: another gear.
  float u = abs(p.x - .29) - .17; float lx = length(p.yz - vec2(0, PIPE_Z)); d = min(d, sdRod(vec2(lx, u), .036, .016, .004));
  d = min(d, max(gear(p.yz - vec2(0, PIPE_Z), 16., .0145, 0.), abs(p.x - WALL_X + .02) - .012)); d = min(d, sdRod(vec2(lx, p.x - WALL_X + .045), .060, .016, .005));
  res = best(res, d, BRASS);
  float coil = p.z + .275 - .026 * atan(p.y, p.x) / (2. * PI); coil -= .026 * clamp(round(coil / .026), -2., 2.);
  d = length(vec2(l - .043, coil)) - .0085; d = min(d, sdRod(vec2(l, p.z + .30), .020, .10, .003)); d = min(d, sdRod(vec2(lx, p.x - .275), .023, .275, .003));
  // A brace, bent like a bow.
  d = min(d, max(length(vec2(length(p.xz - vec2(.25, PIPE_Z - .27)) - .27, p.y)) - .013, max(.25 - p.x, PIPE_Z - .27 - p.z)));
  res = best(res, d, COPPER);
  // The valve that dims it.
  vec3 v = p - vec3(.27, -.075, PIPE_Z); a = atan(v.z, v.x); s = PI / 2.; a -= s * round(a / s); l = length(v.xz);
  d = min(length(vec2(l - .055, v.y)) - .0075, max(length(vec2(l * sin(a), v.y)) - .005, l - .055)); d = min(d, sdRod(vec2(l, v.y - .035), .011, .05, .003));
  return best(res, d, RED);
}
// ---- the great clock; x to the right, y away from the viewer, z up from its hub
float cog(vec3 p, float teeth, float m, float turn, float spokes, float thick) {
  float R = .5 * teeth * m, l = length(p.xz), s = 2. * PI / spokes, a = atan(p.z, p.x) - turn; a -= s * round(a / s);
  float d = max(gear(p.xz, teeth, m, turn), -max(max(l - .74 * R, .30 * R - l), .045 * R + .012 - abs(l * sin(a))));
  d = smax(d, abs(p.y) - thick, .035); return min(d, sdRod(vec2(l, p.y), .13 * R + .01, thick + .05, .01));
}
float studs(vec3 p, float n, float R, float r) {
  float s = 2. * PI / n, a = atan(p.z, p.x); a -= s * (floor(a / s) + .5); float l = length(p.xz); return length(vec3(l * cos(a) - R, p.y, l * sin(a))) - r;
}
// A hand in its own frame: v along it, with a hollow ring and a pointed tip.
float hand(vec2 q, float turn, float len, float w) {
  q = vec2(q.x * cos(turn) - q.y * sin(turn), q.x * sin(turn) + q.y * cos(turn)); float at = .66 * len;
  float d = max(abs(q.x) - mix(w, .55 * w, clamp(q.y / len, 0., 1.)), max(q.y - at, -.42 - q.y));
  d = max(d, -(length(q - vec2(0, at)) - 1.6 * w)); d = min(d, abs(length(q - vec2(0, at)) - 2.1 * w) - .55 * w);
  float tip = (q.y - at - 2.5 * w) / (len - at - 2.5 * w); d = min(d, max(abs(q.x) - 1.5 * w * (1. - tip), max(-tip, tip - 1.) * .2) * .9);
  return min(d, length(q - vec2(0, -.42)) - 1.9 * w);
}
const float DRUM = 2.12, HOLE = 1.40, PLATES = 1.76;  // radii: the numeral ring's edges, its glowing plates
vec2 plateAt(vec2 q, out float hour) {
  float s = PI / 6., a = atan(q.x, q.y); hour = round(a / s); a -= s * hour; hour = mod(hour + 12., 12.); return length(q) * vec2(sin(a), cos(a)) - vec2(0, PLATES);
}
vec2 clockwork(vec3 p) {
  float b = sdBox(p - vec3(0, .12, .15), vec3(4.1, .56, 4.), 0.); if (b > .4) return vec2(b, IRON);
  float l = length(p.xz), d, x = abs(p.x), hour; vec3 m = vec3(x, p.yz);
  // Drum, numeral ring and the glass behind the movement.
  vec2 res = vec2(max(max(l - DRUM + .02, HOLE - l), abs(p.y - .22) - .28), IRON);
  res = best(res, sdRod(vec2(l, p.y - .48), HOLE + .1, .02, .005), HEARTH);
  vec2 q = plateAt(p.xz, hour); float plate = sdBox2(q, vec2(.30, .235), .10);
  res = best(res, max(plate, abs(p.y + .07) - .05) * .9, NUMERAL);
  d = max(abs(plate - .012) - .022, abs(p.y + .08) - .06) * .9;
  // The great gear around it all, with its rivets.
  d = min(d, smax(max(gear(p.xz, 48., .1, 0.), DRUM - .02 - l), abs(p.y - .07) - .09, .040));
  d = min(d, studs(p + vec3(0, .02, 0), 36., 2.23, .036)); d = min(d, studs(p + vec3(0, .06, 0), 12., PLATES + .16, .034)); d = min(d, studs(p + vec3(0, .06, 0), 12., PLATES - .16, .034));
  res = best(res, d, BRASS);
  d = min(length(vec2(l - DRUM, p.y + .06)) - .050, length(vec2(l - HOLE, p.y + .06)) - .050); res = best(res, d, COPPER);
  // The movement: four wheels that mesh.
  if (l < HOLE + .2) {
    d = cog(p - vec3(-.420, .14, -.380), 24., .07, 0., 6., .05); d = min(d, cog(p - vec3(.100, .14, .877), 12., .07, .4538, 4., .05)); res = best(res, d, BRASS);
    d = cog(p - vec3(.754, .14, .244), 14., .07, .2045, 5., .05); d = min(d, cog(p - vec3(-.866, .14, .723), 10., .07, .0489, 4., .05)); res = best(res, d, COPPER);
  }
  if (l < DRUM) {
    d = max(hand(p.xz, -.98, 1.12, .062), abs(p.y + .21) - .018); d = min(d, max(hand(p.xz, .84, 1.86, .050), abs(p.y + .27) - .018));
    res = best(res, d, IRON); res = best(res, sdRod(vec2(l, p.y + .15), .115, .17, .03), BRASS);
  }
  // Gears on both galleries turn the rim.
  d = cog(p - vec3(-2.539, .07, 1.778), 14., .1, .2119, 5., .07); d = min(d, cog(p - vec3(2.285, .07, 1.785), 10., .1, .3910, 4., .07)); res = best(res, d, COPPER);
  d = cog(p - vec3(-2.951, .07, 2.798), 8., .1, .6850, 4., .07); d = min(d, cog(p - vec3(3.305, .07, 2.197), 12., .1, .1164, 5., .07)); res = best(res, d, BRASS);
  d = min(sdSeg(p, vec3(-2.539, .24, 1.778), vec3(-2.80, .24, -1.3), .045), sdSeg(p, vec3(-2.539, .24, 1.778), vec3(-2.951, .24, 2.798), .04));
  d = min(d, min(sdSeg(p, vec3(2.285, .24, 1.785), vec3(2.80, .24, -1.3), .045), sdSeg(p, vec3(2.285, .24, 1.785), vec3(3.305, .24, 2.197), .04)));
  d = min(d, sdBox(m - vec3(2.30, .30, -1.24), vec3(.50, .10, .10), .01)); res = best(res, d, IRON);
  // Steam: a pipe under the rim with collars and two gauges, a boiler on top with five whistles.
  float bow = length(vec2(l - 2.68, p.y - .06)); d = max(bow - .050, p.z + 1.10);
  vec3 k = p - vec3(0, .06, 2.70); d = min(d, sdRod(vec2(length(k.yz), k.x), .17, .86, .06)); d = min(d, length(m - vec3(.62, .06, 2.45)) - .09); res = best(res, d, COPPER);
  float a = atan(p.x, -p.z), c = .27 * round(a / .27); d = max(bow - .078, max(abs(l * sin(a - c)) - .035, p.z + 1.10));
  d = min(d, sdRod(vec2(length(k.yz), abs(abs(k.x) - .44) - .30), .184, .022, .006));
  float i = clamp(round(p.x / .29), -2., 2.), h = .52 - .14 * abs(i), r = length(p.xy - vec2(.29 * i, .06)); vec3 w = vec3(r, p.z - 2.80, 0);
  float pipe = sdRod(vec2(r, w.y - h), .080, h, .02); pipe = max(pipe, -sdBox2(vec2(r - .08, w.y - .26), vec2(.035, .035), 0.)); pipe = min(pipe, sdRod(vec2(r, w.y - 2. * h), .095, .02, .008)); pipe = min(pipe, length(vec2(r, w.y - 2. * h - .05)) - .04);
  d = min(d, pipe); vec3 g = m - vec3(1.77, -.06, -2.01); d = min(d, length(vec2(length(g.xz) - .27, g.y + .05)) - .035);
  // The pendulum, and the weights on their chains.
  vec2 e = p.xz * rot(-.11); float y = p.y + .16; d = min(d, max(min(length(vec2(e.x, y)) - .022, length(vec2(abs(e.x) - .085, y)) - .016), abs(e.y + 2.65) - .55));
  d = min(d, sdBox(vec3(e.x, y, e.y + 2.72), vec3(.12, .03, .03), .008)); d = min(d, sdRod(vec2(length(e + vec2(0, 3.30)), y), .29, .05, .04));
  vec3 t = p - (p.x < 0. ? vec3(-.86, .20, -2.72) : vec3(.95, .20, -3.02)); d = min(d, sdRod(vec2(length(t.xy), t.z), .115, .22, .02)); d = min(d, max(length(t.xy) - .013, max(-t.z, t.z + (p.x < 0. ? -2.72 : -3.02) + 1.9)));
  res = best(res, d, BRASS); res = best(res, min(length(vec2(length(e + vec2(0, 3.30)) - .20, y + .05)) - .025, length(vec3(e.x, y + .04, e.y + 3.30)) - .07), COPPER);
  return best(res, sdRod(vec2(length(g.xz), g.y), .26, .04, .005), DIAL);
}
// ---- what stands at the aisle's end of each bookcase; x points into the room's side, 0 at the pilaster
vec2 pilaster(vec3 p, float k, float side) {
  vec2 res = vec2(sdBox(p - vec3(.10, 0, 2.1), vec3(.10, .43, 2.12), .01), WOOD);
  res = best(res, sdBox(vec3(p.x - .06, p.y, abs(p.z - 2.42) - .0), vec3(.075, .30, 1.45), .02), WOOD);
  res = best(res, sdBox(p - vec3(.10, 0, .17), vec3(.17, .50, .17), .02), WOOD); res = best(res, sdBox(p - vec3(.10, 0, 4.10), vec3(.20, .53, .10), .03), WOOD);
  res = best(res, sdBox(p - vec3(.10, 0, 3.94), vec3(.15, .48, .05), .02), BRASS);
  // The pipe runs up beside it, with collars, a gauge and a valve.
  vec3 q = p - vec3(-.075, -.28, 0); float r = length(q.xy);
  res = best(res, max(r - .042, p.z - LOW), COPPER);
  float c = p.z - .55; c -= 1.15 * clamp(round(c / 1.15), 0., 3.); res = best(res, sdRod(vec2(r, c), .064, .030, .008), BRASS);
  vec3 g = p - vec3(-.13, -.28, 2.12 + .22 * (hash1(k + side * 9.) - .5)); res = best(res, sdRod(vec2(length(g.yz), g.x), .115, .035, .012), BRASS); res = best(res, sdRod(vec2(length(g.yz), g.x + .034), .096, .004, .001), DIAL);
  vec3 v = p - vec3(-.20, -.28, 1.35); float a = atan(v.z, v.y), s = PI / 2.5; a -= s * round(a / s); float l = length(v.yz);
  float wheel = min(length(vec2(l - .105, v.x)) - .012, max(length(vec2(l * sin(a), v.x)) - .008, l - .105)); wheel = min(wheel, sdRod(vec2(l, v.x - .06), .014, .07, .003)); res = best(res, wheel, RED);
  // A plate with the case's number.
  res = best(res, sdBox(p - vec3(-.018, -.02, 2.12), vec3(.008, .13, .075), .004), BRASS);
  vec2 L = lamp(p - vec3(LAMP_AT.x - AISLE, LAMP_AT.y - .02, LAMP_AT.z));
  return L.x < res.x ? L : res;
}
vec2 statue(vec3 p, float k) {
  float b = max(max(abs(p.x), abs(p.y)) - .5, p.z - 2.35); if (b > .3) return vec2(b, PLINTH);
  vec2 res = vec2(sdBox(p - vec3(0, 0, .52), vec3(.20, .20, .52), .015), PLINTH);
  res = best(res, sdBox(p - vec3(0, 0, .08), vec3(.27, .27, .08), .02), PLINTH); res = best(res, sdBox(p - vec3(0, 0, 1.05), vec3(.26, .26, .045), .02), PLINTH);
  res = best(res, sdBox(p - vec3(0, 0, .985), vec3(.225, .225, .015), .006), BRASS);
  float h = .95; vec3 q = (p - vec3(0, 0, 1.095)) / h; q.xy *= rot(1.9);
  float d = mod(k, 2.) < .5 ? knight(q) : king(q); return best(res, d * h * .9, MARBLE);
}
float ladder(vec3 p) {  // leans against the shelves
  p.yz *= rot(-.16); float d = max(length(vec2(abs(p.x) - .21, p.y)) - .020, max(p.z - 3.7, .02 - p.z));
  float r = p.z - .30 * clamp(round(p.z / .30), 1., 12.); return min(d, max(length(vec2(p.y, r)) - .014, abs(p.x) - .21));
}
bool ofClock(vec3 p) { return abs(p.y - CLOCK_AT.y) < .8 && clockwork(p - CLOCK_AT).x < .01; }
vec2 map(vec3 p) {
  vec2 res = vec2(p.z, FLOOR); float side = p.x < 0. ? 0. : 1.; vec3 q = vec3(abs(p.x), p.yz);
  float k = bay(p.y), l = p.y - FIRST - k * BAY, seed = k * 3.1 + side * 17.;
  float ends = min(res.x, max(.5 * BAY - abs(l), 0.) + .3);
  vec2 r;
  if (p.z < LOW + .6) {
    r = bookcase(vec3(q.x - AISLE - .2, l, p.z - FOOT + .02), DEPTH - AISLE, LOW - FOOT - .1, seed); if (r.x < res.x) res = r;
    res = best(res, sdBox(vec3(q.x - AISLE - 2.2, l, p.z - .17), vec3(2.2, .44, .19), .01), WOOD);
    vec3 e = vec3(q.x - AISLE, l, p.z); if (e.x > -1.2 && e.x < .6) { r = pilaster(e, k, side); if (r.x < res.x) res = r; } else res.x = min(res.x, max(abs(e.x + .3) - .75, .15));
    vec3 s = vec3(q.x - 2.28, l + .02, p.z); s.x += .02; r = statue(s, k + side); if (r.x < res.x) res = r;
    if (mod(k + side, 3.) == 1.) res = best(res, ladder(vec3(q.x - AISLE - 1.05, l + 1.02, p.z)) * .9, BRASS);
  } else res.x = min(res.x, p.z - LOW - .3);
  // The gallery: its floor on brackets, a railing of iron with a brass handrail.
  float slab = sdBox2(vec2(q.x - 5.1, p.z - LOW - .14), vec2(2.45, .13), .02); res = best(res, slab, WOOD);
  res = best(res, length(vec2(q.x - 2.68, p.z - LOW - .05)) - .045, BRASS);
  if (p.z > LOW) {
    float bars = p.y - .16 * round(p.y / .16), z = p.z - LOW - .27, x = q.x - 2.80;
    float d = max(length(vec2(x, bars)) - .011, max(-z, z - .92)); d = min(d, sdBox2(vec2(x, z - .10), vec2(.012, .014), .003)); d = min(d, sdBox2(vec2(x, z - .74), vec2(.012, .012), .003));
    d = min(d, max(abs(length(vec2(p.y - .32 * round(p.y / .32), z - .83)) - .075) - .010, abs(x) - .010));
    res = best(res, d, IRON); res = best(res, length(vec2(x, z - .95)) - .034, BRASS);
    vec3 e = vec3(x, l, z); res = best(res, sdRod(vec2(length(e.xy), z - .52), .045, .55, .01), IRON); res = best(res, length(e - vec3(0, 0, 1.13)) - .065, BRASS);
    r = bookcase(vec3(q.x - UPPER, l, p.z - LOW - .27), BACK - UPPER, 2.75, seed + 40.); if (r.x < res.x) res = r;
    res = best(res, sdBox(vec3(q.x - UPPER + .05, l, p.z - LOW - 1.65), vec3(.06, .43, 1.42), .01), WOOD);
  }
  // Walls, the vault and its ribs of riveted iron.
  float vault = BACK - length(vec2(q.x, max(p.z - SPRING, 0.))); if (p.z < LOW) vault = DEPTH - q.x;
  res = best(res, vault, WALL);
  float rib = max(max(vault - .34, abs(l) - .055), 7.1 - p.z); rib = min(rib, max(max(abs(vault - .33) - .02, abs(l) - .15), 7.1 - p.z)); res = best(res, rib, IRON);
  float beam = atan(q.x, max(p.z - SPRING, .01)); beam -= .39 * round(beam / .39); res = best(res, max(max(vault - .16, abs(beam) * 5.2 - .05), SPRING - p.z), IRON);
  res.x = min(res.x, ends > .3 ? ends : res.x);
  r = clockwork(p - CLOCK_AT); if (r.x < res.x) res = r;
  return best(res, END - p.y, NIGHTFALL);
}
float march(vec3 o, vec3 d, float far, out int m) {
  float t = 0.; m = -1;
  for (int i = 0; i < 220; i++) {
    vec3 p = o + d * t; if (t > far || p.y < -4.) return -1.;
    vec2 r = map(p); if (r.x < .0006 + .0004 * t) { m = int(r.y + .5); return t; } t += r.x;
  }
  return t;
}
vec3 normalAt(vec3 p, float e) {
  vec2 k = vec2(e, -e);
  return normalize(k.xyy * map(p + k.xyy).x + k.yyx * map(p + k.yyx).x + k.yxy * map(p + k.yxy).x + k.xxx * map(p + k.xxx).x);
}
float line2(vec2 p, vec2 a, vec2 b) { vec2 q = p - a, d = b - a; return length(q - d * clamp(dot(q, d) / dot(d, d), 0., 1.)); }
// The hour in Roman figures, `h` = 0 for XII. A numeral is a number in base 4: 1 is I, 2 is V, 3 is X.
float roman(vec2 p, int h) {
  int code = int[12](53, 1, 5, 21, 85, 2, 9, 37, 149, 7, 3, 13)[h]; float width = 0.; vec3 wide = vec3(.105, .205, .215);
  for (int c = code; c > 0; c /= 4) width += wide[c % 4 - 1];
  float x = .5 * width, d = 9.; const float H = .155;
  for (int c = code; c > 0; c /= 4) {
    int k = c % 4 - 1; float w = wide[k]; vec2 q = p - vec2(x - .5 * w, 0); x -= w; float e = .5 * w - .035;
    if (k == 0) d = min(d, line2(q, vec2(0, -H), vec2(0, H)) - .024);
    else if (k == 1) d = min(d, min(line2(q, vec2(-e, H), vec2(0, -H)) - .024, line2(q, vec2(e, H), vec2(0, -H)) - .012));
    else d = min(d, min(line2(q, vec2(-e, H), vec2(e, -H)) - .024, line2(q, vec2(e, H), vec2(-e, -H)) - .012));
    if (k != 1 || q.y > 0.) d = min(d, max(abs(abs(q.y) - H) - .012, abs(q.x) - .5 * w + .006));  // V has no foot
  }
  return d;
}
vec3 numeralGlass(vec2 q) {
  float hour; vec2 p = plateAt(q, hour); float edge = clamp(-sdBox2(p, vec2(.30, .235), .10) / .20, 0., 1.);
  vec3 c = mix(vec3(.85, .34, .07), vec3(1.35, .78, .31), pow(edge, .7)); return mix(vec3(.010, .005, .003), c, smoothstep(-.006, .008, roman(p, int(hour + .5))));
}
// The glass behind the movement, lit by the boiler's fire.
vec3 hearth(vec2 q) { float l = length(q); return mix(vec3(1.35, .56, .13), vec3(.20, .040, .006), smoothstep(.0, HOLE, l)) * (.55 + .9 * fbm(q * 2.6, 3)); }
// A tall window at the far end, with panes like a chessboard and the night outside.
vec3 farWindow(vec2 q) {
  vec2 p = vec2(abs(q.x), q.y - 3.2); float d = p.y < 0. ? max(p.x - 1.35, -2.1 - p.y) : length(p) - 1.35; if (d > 0.) return vec3(.012, .007, .004);
  vec2 g = vec2(q.x, q.y - 3.2) / .3375, i = floor(g); g = abs(fract(g) - .5); float pane = mod(i.x + i.y, 2.) < .5 ? 1. : .45;
  return NIGHT * .24 * pane * mix(1.3, .5, clamp(-p.y / 2.1, 0., 1.)) * smoothstep(.47, .40, max(g.x, g.y)) + vec3(.012, .007, .004);
}
float whistleSteam(vec3 c) {  // drifts to the right as it rises
  float h = c.z - 3.30 + .5 * abs(c.x), w = .30 + .42 * h; if (h < 0. || h > 4.) return 0.;
  vec2 q = vec2(c.x - .07 * h * h, c.y - .06); float n = fbm(vec3(q * 2.1, c.z * 1.5 - 3.) + .9 * fbm(vec3(q * 1.3, c.z), 3), 5), wide = 1. - abs(q.x) / (w + .25);
  return smoothstep(.36, .74, n + .35 * wide - .12) * smoothstep(0., .5, wide) * smoothstep(0., .5, h) * smoothstep(4., .5, h);
}
void surface(vec3 p, int m, inout vec3 n, out vec3 al, out float gloss, out float blur, out bool metal) {
  bool works = ofClock(p); gloss = .04; blur = .3; metal = false; float side = p.x < 0. ? 0. : 1.; vec3 q = vec3(abs(p.x), p.yz); float k = bay(p.y), l = p.y - FIRST - k * BAY;
  if (m == FLOOR) {
    // Herringbone parquet, waxed, with a runner down the aisle.
    vec2 g = p.xy * rot(PI / 4.) / .16; vec2 c = floor(g); float s = mod(c.x + c.y, 2.); vec2 b = s < .5 ? vec2(g.x * .25, fract(g.y)) : vec2(g.y * .25, fract(g.x));
    float w = fbm(vec2(b.x * 6. + hash21(c) * 40., b.y * 5.), 4); al = mix(hex(0x2a140a), hex(0x7a4522), w) * (.7 + .5 * hash21(c)); al *= mix(.45, 1., smoothstep(.0, .06, min(b.y, 1. - b.y)));
    gloss = .10; blur = .035 + .04 * w;
    if (abs(p.x) < 1.25) { float e = 1.25 - abs(p.x); al = mix(hex(0x4a0f12), hex(0x6e1b18), noise(p * 150.)); if (abs(e - .16) < .03 || abs(e - .24) < .012) al = hex(0xa87a35); else if (e < .10) al = hex(0x1d2a22); gloss = .02; blur = .5; }
  } else if (m == WOOD || m == PLINTH) {
    vec3 g = p.z > LOW - .1 && p.z < LOW + .3 ? p.zxy : p; float w = fbm(vec3(g.xy * 26., g.z * 2.2), 5); al = mix(hex(0x1c0e08), hex(0x64391f), w); gloss = .07; blur = .10;
    if (m == PLINTH) { al = mix(hex(0x17120f), hex(0x4a3a30), smoothstep(.45, .7, fbm(p * 5., 5))); gloss = .09; blur = .04; }
  } else if (m == BOOK) {
    bool up = p.z > LOW + .2; vec3 b = up ? vec3(q.x - UPPER, l, p.z - LOW - .27) : vec3(q.x - AISLE - .2, l, p.z - FOOT + .02);
    Shelf s = shelfAt(b.x, b.z - .02, (k * 3.1 + side * 17.) + (up ? 40. : 0.) + step(0., l) * 5.); float own = hash21(s.id * 3.1 + s.i), h = s.h > .36 ? hash21(s.id + 3.) : own;
    al = h < .26 ? hex(0x6e1a14) : h < .44 ? hex(0x5a3218) : h < .60 ? hex(0x1f3d28) : h < .74 ? hex(0x8a5a2c) : h < .85 ? hex(0x1c2f4a) : h < .94 ? hex(0x3a2016) : hex(0xb9a27a);
    al *= (.70 + .45 * own) * (.75 + .5 * fbm(p * 30., 3)); float t = (s.v - .017) / s.tall, w = GROUP / s.n;
    float bands = min(min(abs(t - .10), abs(t - .90)), min(abs(t - .32), abs(t - .74))) * s.tall; float gold = smoothstep(.0045, .002, bands);
    if (abs(t - .60) < .075) { al = mix(al, own < .5 ? hex(0x1a0d09) : hex(0x5a1512), .8); gold = max(gold, step(abs(abs(t - .60) - .028), .012) * step(abs(s.u), w * .30) * step(.35, noise(vec2(p.x * 420., p.z * 60.)))); }
    gold = max(gold, smoothstep(.003, .0, abs(abs(s.u) * 1.6 + abs(t - .20) * s.tall - .012)));
    if (n.z > .7) { al = hex(0xb59a6a); gold = 0.; } al = mix(al, hex(0xc9963f), gold * .85); gloss = .05 + .25 * gold; blur = .18;
  } else if (m == BRASS) { float w = fbm(p * 11., 4); al = mix(vec3(.94, .64, .26), vec3(.52, .28, .09), smoothstep(.42, .75, w)); metal = true; blur = .10 + .14 * w; }
  else if (m == COPPER) { float w = fbm(p * 8., 4); al = mix(vec3(.93, .44, .24), vec3(.40, .15, .07), smoothstep(.42, .75, w)); al = mix(al, vec3(.20, .40, .32), .5 * smoothstep(.64, .78, fbm(p * 6. + 3., 4))); metal = true; blur = .14 + .14 * w; }
  else if (m == IRON) { al = vec3(.055, .045, .040); gloss = .12; blur = .22; }
  else if (m == RED) { al = vec3(.36, .035, .022); gloss = .08; blur = .10; }
  else if (m == MARBLE) {
    float v = abs(fbm(p * 3.4 + 2. * fbm(p * 2. + 5., 4), 5) - .5); al = side < .5 ? mix(vec3(.42, .36, .30), vec3(.78, .72, .63), smoothstep(.0, .07, v)) : mix(vec3(.22, .19, .16), vec3(.020, .017, .016), smoothstep(.0, .035, v)); gloss = .07; blur = .05;
  } else if (m == DIAL && works) { vec2 g = (vec2(q.x, p.z) - CLOCK_AT.xz - vec2(1.77, -2.01)) / .26; if (p.x < 0.) g.x = -g.x; float r = length(g), a = atan(g.x, g.y), s = .47, t = a - s * round(a / s); al = hex(0xf6e6c0); if (r > .58 && r < .84 && abs(t) * r < .045 && abs(a) < 2.5) al = hex(0x20140b); vec2 e = p.x < 0. ? vec2(-.6, .8) : vec2(.75, .66); if (abs(dot(g, vec2(e.y, -e.x))) < .07 && dot(g, e) > -.25 && dot(g, e) < .72) al = hex(0x7a1a10); }
  else if (m == DIAL) { vec2 g = vec2(l + .28, p.z - 2.12 - .22 * (hash1(k + side * 9.) - .5)) / .096; if (side < .5) g.x = -g.x; float r = length(g), a = atan(g.x, g.y), s = .314, t = a - s * round(a / s); al = hex(0xf0e0ba); if (r > .66 && r < .86 && abs(t) * r < .035 && abs(a) < 2.4) al = hex(0x20140b); vec2 e = vec2(sin(k * 1.7), cos(k * 1.7)); if (abs(dot(g, vec2(e.y, -e.x))) < .045 && dot(g, e) > -.2 && dot(g, e) < .7) al = hex(0x7a1a10); }
  else {  // the walls: dark green silk above the cases, the vault between its ribs
    al = p.z > SPRING ? mix(hex(0x1a1009), hex(0x3a2413), fbm(p * vec3(1., 8., 8.), 4)) : hex(0x15211a) * (.7 + .6 * fbm(p * 3., 4));
  }
  // The clock faces a dark hall: as a mirror its metal would be black, so part of it is dull with age.
  if (works && metal) { metal = rnd() < .80; blur = .07 + .5 * blur; gloss = .10; if (!metal) al *= .55; }
  if (works && m == IRON) { al *= .55; gloss = .05; }
  // The rim is turned on a lathe: its fine grooves smear a light into a ray.
  vec2 rim = p.xz - CLOCK_AT.xz; if (works && m == BRASS && n.y < -.9 && length(rim) > DRUM && length(rim) < 2.6) n = normalize(n + .34 * (rnd() + rnd() - 1.) * vec3(normalize(rim), 0).xzy);
}
// The filament of a lamp's bulb: six wires up and down. o, d: the ray, seen from the bulb.
vec3 bulbLight(vec3 o, vec3 d, float facing) {
  float near = 9.;
  for (int i = 0; i < 6; i++) {
    float a = PI / 3. * (float(i) + .25), b = a + (i % 2 == 0 ? .5 : -.5); vec3 lo = vec3(.024 * cos(a), .024 * sin(a), -.045), hi = vec3(.050 * cos(b), .050 * sin(b), .088), e = hi - lo;
    // The closest points of the ray and the wire.
    float ee = dot(e, e), de = dot(d, e); vec3 w = o - lo; float u = clamp((dot(e, w) - de * dot(d, w)) / (ee - de * de), 0., 1.); vec3 q = lo + e * u - o; near = min(near, length(q - d * dot(q, d)));
  }
  // Thin glass: a glow that fills it, and a bright rim where one looks along its wall.
  vec3 glass = mix(vec3(.30, .085, .012), vec3(.52, .19, .034), facing) + vec3(.9, .42, .12) * pow(1. - facing, 4.);
  return glass + vec3(1.25, .55, .15) * exp(-near / .020) + vec3(5., 3.6, 1.8) * smoothstep(.0050, .0022, near);
}
// What the clock mirrors, the hall behind the viewer: a chandelier, tall lamps on both sides, a dark floor.
vec3 front(vec3 d) {
  vec3 c = mix(vec3(.030, .013, .005), vec3(.50, .27, .11), smoothstep(-.35, .30, d.z + .5 * d.x * d.x));
  c += vec3(1., .74, .42) * 9. * smoothstep(.90, .97, dot(d, normalize(vec3(-.42, -.78, .46)))); c += vec3(1., .66, .33) * 4. * smoothstep(.10, .03, abs(abs(d.x) - .40)) * smoothstep(.50, .20, abs(d.z - .10));
  return c;
}
vec4 render(vec2 px) {
  vec2 uv = (px - iResolution * vec2(.5, .40)) / iResolution.x;
  vec3 o = vec3(0, 0, EYE), d = normalize(vec3(uv.x * 1.2, 1., uv.y * 1.2 + .015)), sum = vec3(0), thr = vec3(1); bool seen = true, works = false, only = true;
  for (int b = 0; b < 5; b++) {
    int m; float t = march(o, d, works ? 2.5 : 70., m); int m2;
    if (b == 0) {  // haze in the light of the lamps, and dust that glows near them
      float far = t < 0. ? 40. : min(t, 26.), s = far * rnd(); vec3 h = o + d * s; float k = bay(h.y); vec3 L = vec3(sign(h.x) * LAMP_AT.x, FIRST + k * BAY - .02, LAMP_AT.z) - h; float dens = far * .010 * (.6 + .8 * fbm(h * .9, 3));
      sum += dens * LAMP_COLOR * .075 / (dot(L, L) + .10);
      sum += dens * NIGHT * .20 * smoothstep(3.5, 9., h.z);
      float at = (CLOCK_AT.y - .5 + 1.1 * rnd() - o.y) / d.y; if (t < 0. || at < t) { float a = .75 * whistleSteam(o + d * at - CLOCK_AT); sum += a * vec3(.36, .27, .19); thr *= 1. - a; }
    }
    if (t < 0.) { if (works && only) sum += thr * front(d); break; }
    vec3 p = o + d * t; if (m == NIGHTFALL) { sum += thr * farWindow(p.xz); break; }
    if (m == NUMERAL) { sum += thr * numeralGlass(p.xz - CLOCK_AT.xz); break; } if (m == HEARTH) { sum += thr * hearth(p.xz - CLOCK_AT.xz); break; }
    if (m == GLOBE) {
      if (!seen) break; if (b > 0) { sum += thr * vec3(2.6, 1.45, .55); break; }
      vec3 c = vec3(sign(p.x) * LAMP_AT.x, FIRST + bay(p.y) * BAY - .02, LAMP_AT.z); sum += bulbLight(o - c, d, max(dot(-d, normalAt(p, .002)), 0.)) * thr;
      for (int i = 0; i < 90; i++) { float r = bulb(p - c); if (r > .004) break; p += d * max(-r, .003); }
      o = p; thr *= .55; continue;
    }
    vec3 n = normalAt(p, max(.0007, .0004 * t)), al; float gloss, blur; bool metal; if (dot(n, d) > 0.) n = -n;
    surface(p, m, n, al, gloss, blur, metal);
    // The front of the hall is only there for the clock's own shine, or it would light the carpet by way of the clock.
    works = ofClock(p); only = only && works; if (b == 0) { float air = 1. - exp(-t * (works ? .009 : .020)); sum += thr * air * vec3(.034, .017, .0075); thr *= 1. - air; }
    vec3 q = p + n * (.0015 + .0005 * t);
    if (metal || rnd() < gloss + (1. - gloss) * .8 * pow(1. - clamp(dot(-d, n), 0., 1.), 5.)) {
      if (metal) { thr *= al; sum += thr * vec3(.05, .026, .012); } seen = true; o = q; d = normalize(reflect(d, n) + blur * cosineDir(n)); if (dot(d, n) < 0.) d = reflect(d, n); continue;
    }
    // One of the lamps close by, and now and then one across the aisle.
    float k = clamp(bay(p.y) + floor(rnd() * 3.) - 1., -1., LAST), s = p.x < 0. ? -1. : 1., pick = .75; if (rnd() > pick) { s = -s; pick = 1. - pick; }
    vec3 L = vec3(s * LAMP_AT.x, FIRST + k * BAY - .02, LAMP_AT.z) + (vec3(rnd(), rnd(), rnd()) - .5) * .13 - q; float r2 = dot(L, L); L /= sqrt(r2);
    if (dot(n, L) > 0. && march(q, L, sqrt(r2) - .20, m2) < 0.) sum += thr * al * LAMP_COLOR * dot(n, L) / (r2 + .04) * 3. / pick * .62;
    // The clock has a lamp of its own, above the picture.
    if (works) {
      vec3 C = CLOCK_AT + vec3(-2.2, -4.2, 2.6) + (vec3(rnd(), rnd(), rnd()) - .5) * .5 - q; r2 = dot(C, C); C /= sqrt(r2); if (dot(n, C) > 0. && march(q, C, sqrt(r2) - .3, m2) < 0.) sum += thr * al * LAMP_COLOR * dot(n, C) / r2 * 3.2;
    }
    // Each alcove has a reading lamp, hidden from here by the case in front of it.
    if (abs(p.x) > 2.9 && p.z < LOW) {
      vec3 A = vec3(sign(p.x) * 4.1, FIRST + (floor((p.y - FIRST) / BAY) + .5) * BAY, 3.5) + (vec3(rnd(), rnd(), rnd()) - .5) * .3 - q; r2 = dot(A, A); A /= sqrt(r2);
      if (dot(n, A) > 0. && march(q, A, sqrt(r2) - .2, m2) < 0.) sum += thr * al * LAMP_COLOR * dot(n, A) / (r2 + .15) * .75;
    }
    // The gallery has its own, dimmer lights: a soft glow from the vault's crown, with night in it.
    if (rnd() < .5) { vec3 C = vec3((rnd() - .5) * 3., p.y + (rnd() - .5) * 6., 11.8) - q; r2 = dot(C, C); C /= sqrt(r2); if (dot(n, C) > 0. && march(q, C, sqrt(r2) - .9, m2) < 0.) sum += thr * al * (NIGHT * 3.4 + vec3(.55, .30, .12)) * dot(n, C) * 16. / (r2 + 4.); }
    thr *= al; o = q; d = cosineDir(n); seen = false;
  }
  return vec4(min(sum, vec3(3.6)), 1);
}
