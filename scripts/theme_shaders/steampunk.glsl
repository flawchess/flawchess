// Brass, copper and iron for the Steampunk Library. One object per SCENE, seen by a parallel camera that
// looks along +y; pixels beside the object are transparent. One unit is 100 units of the still lifes'
// drawing. The candle and the hourglass's stand are seen a little from above, like the books under them;
// the hourglass's wheel and gears straight from the front (PITCH 0), so CSS can turn them.
#include "common.glsl"
const int BRASS = 0, COPPER = 1, IRON = 2, WOOD = 3, DIAL = 4, OLD = 5, RED = 6;
const vec3 KEY = normalize(vec3(-.52, -.55, .66));
vec3 dialAt = vec3(0); float dialR = .1, needle = .7;

vec2 best(vec2 a, float d, int m) { return d < a.x ? vec2(d, m) : a; }
// A gear in the plane q; a tooth points along +x.
float gear(vec2 q, float teeth, float pitch, float tall) {
  float a = atan(q.y, q.x);
  return (length(q) - pitch - tall * clamp(1.9 * cos(teeth * a), -1., 1.)) * .55;
}
float slab(float d, float along, float h) { return smax(d, abs(along) - h, .012); }
float ringXZ(vec3 p, float R, float r) { return length(vec2(length(p.xz) - R, p.y)) - r; }
float ringXY(vec3 p, float R, float r) { return length(vec2(length(p.xy) - R, p.z)) - r; }
float rodZ(vec3 p, float r, float h, float e) { return sdRod(vec2(length(p.xy), p.z), r, h, e); }
float rodY(vec3 p, float r, float h, float e) { return sdRod(vec2(length(p.xz), p.y), r, h, e); }
float rodX(vec3 p, float r, float h, float e) { return sdRod(vec2(length(p.yz), p.x), r, h, e); }
// `n` studs on a circle around the z axis (or, with xzy, around y).
float studs(vec3 p, float n, float R, float r) {
  float s = 2. * PI / n, a = atan(p.y, p.x); a -= s * round(a / s);
  float l = length(p.xy); return length(vec3(l * cos(a) - R, l * sin(a), p.z)) - r;
}
vec2 gauge(vec2 res, vec3 p, float R) {
  res = best(res, rodY(p, R, .05, .012), OLD);
  res = best(res, ringXZ(p + vec3(0, .052, 0), R, R * .13 + .004), BRASS);
  return best(res, rodY(p + vec3(0, .048, 0), R * .95, .006, .002), DIAL);
}
vec2 valve(vec2 res, vec3 p, float R) {
  res = best(res, rodZ(p + vec3(0, 0, .06), .016, .07, .004), IRON);
  float d = ringXY(p, R, .017), a = atan(p.y, p.x), s = PI / 2.; a -= s * round(a / s);
  float l = length(p.xy); d = min(d, max(length(vec2(l * sin(a), p.z)) - .011, l - R));
  d = min(d, length(p) - .032);
  return best(res, d, RED);
}

#if SCENE == 1  // the candle's holder; x = 0 is the candle
const vec3 AT = vec3(.14, 0, 2.); const vec2 SIZE = vec2(3.2, 4.); const float PITCH = .16;
vec2 map(vec3 p) {
  vec2 res = vec2(9, 0); float l = length(p.xy);
  res = best(res, slab(gear(p.xy, 40., .66, .024), p.z - 1.015, .032), BRASS);
  res = best(res, rodZ(p - vec3(0, 0, 1.055), .56, .016, .008), OLD);
  res = best(res, studs(p - vec3(0, 0, 1.07), 16., .51, .017), BRASS);
  vec3 f = vec3(abs(p.x) - .42, abs(p.y) - .30, p.z - .955); res = best(res, length(f) - .042, OLD);
  // The boiler, with its bands and rivets.
  res = best(res, rodZ(p - vec3(0, 0, 1.16), .43, .10, .02), COPPER);
  float bz = abs(p.z - 1.16) - .078;
  res = best(res, sdRod(vec2(l, bz), .443, .017, .005), BRASS);
  res = best(res, studs(vec3(p.xy, bz), 30., .443, .0105), OLD);
  dialAt = vec3(-.13, -.44, 1.165); dialR = .125; needle = .62;
  res = gauge(res, p - dialAt, dialR);
  // Drip dish and socket.
  res = best(res, sdRod(vec2(l, p.z - 1.275), mix(.40, .20, smoothstep(1.25, 1.31, p.z)), .03, .01) * .8, BRASS);
  res = best(res, rodZ(p - vec3(0, 0, 1.315), .56, .012, .006), BRASS);
  res = best(res, ringXY(p - vec3(0, 0, 1.332), .56, .019), BRASS);
  float cup = max(rodZ(p - vec3(0, 0, 1.41), .255, .10, .012), -(rodZ(p - vec3(0, 0, 1.55), .228, .15, .01)));
  res = best(res, cup, BRASS);
  res = best(res, slab(gear(p.xy, 44., .270, .009), p.z - 1.415, .026), COPPER);
  res = best(res, ringXY(p - vec3(0, 0, 1.51), .248, .016), BRASS);
  // Right: a pipe with a valve to turn the flame. Left: a whistle.
  vec3 q = p - vec3(.62, 0, 1.16);
  float d = rodX(p - vec3(.50, 0, 1.16), .036, .13, .004);
  vec3 e = p - vec3(.63, 0, 1.29); d = min(d, max(length(vec2(length(e.xz) - .13, e.y)) - .036, max(e.z, -e.x)));
  d = min(d, rodZ(p - vec3(.76, 0, 1.41), .036, .12, .004));
  res = best(res, d, COPPER);
  d = rodX(p - vec3(.455, 0, 1.16), .062, .016, .005); d = min(d, rodX(p - vec3(.61, 0, 1.16), .050, .016, .005));
  d = min(d, rodZ(p - vec3(.76, 0, 1.31), .050, .016, .005)); d = min(d, rodZ(p - vec3(.76, 0, 1.53), .056, .030, .008));
  res = best(res, d, BRASS);
  res = best(res, length(p - vec3(.76, 0, 1.565)) - .040, BRASS);
  vec3 v = p - vec3(.76, -.13, 1.43); v.yz *= rot(PI / 2.); res = valve(res, v, .115);
  d = rodX(p - vec3(-.52, 0, 1.14), .030, .13, .004); d = min(d, rodZ(p - vec3(-.65, 0, 1.24), .030, .12, .004));
  d = min(d, length(p - vec3(-.65, 0, 1.14)) - .034); res = best(res, d, COPPER);
  d = max(rodZ(p - vec3(-.65, 0, 1.45), .046, .085, .012), -sdBox(p - vec3(-.65, -.05, 1.405), vec3(.06, .035, .014), .002));
  d = min(d, length((p - vec3(-.65, 0, 1.535)) / vec3(1, 1, 1.1)) - .046); d = min(d, rodZ(p - vec3(-.65, 0, 1.355), .05, .013, .004));
  d = min(d, length(p - vec3(-.65, 0, 1.60)) - .018);
  return best(res, d, BRASS);
}
#elif SCENE == 2  // the hourglass's stand; x = 0 is the wheel's axis, at height 2.22
const vec3 AT = vec3(0, 0, 2.); const vec2 SIZE = vec2(3.2, 4.); const float PITCH = .12;
vec2 map(vec3 p) {
  vec2 res = vec2(9, 0); float x = abs(p.x); vec3 m = vec3(x, p.yz);
  res = best(res, sdBox(p - vec3(0, 0, .925), vec3(1.12, .30, .070), .02), WOOD);
  float d = sdBox(p - vec3(0, 0, .858), vec3(1.17, .34, .017), .008);
  d = min(d, sdBox(p - vec3(0, 0, 1.0), vec3(1.16, .33, .015), .008));
  // Corner plates.
  d = min(d, sdBox(m - vec3(1.045, -.295, .93), vec3(.085, .012, .072), .004));
  res = best(res, d, BRASS);
  vec3 s = p - vec3(0, -.31, .93); s.x -= .17 * clamp(round(s.x / .17), -5., 5.);
  res = best(res, length(s) - .015, BRASS);
  // Bearings of the two gears.
  vec3 c = vec3(.7548, .10, 1.3817);
  d = max(min(sdSeg(vec3(m.x, 0, m.z), vec3(c.x, 0, c.z), vec3(.60, 0, 1.0), .034), sdSeg(vec3(m.x, 0, m.z), vec3(c.x, 0, c.z), vec3(.92, 0, 1.0), .034)), abs(m.y - .10) - .030);
  res = best(res, d, IRON);
  res = best(res, rodY(m - c, .075, .045, .01), BRASS);
  // Columns, with rollers that guide the wheel.
  d = rodZ(m - vec3(1.10, .12, 1.64), .034, .62, .006); res = best(res, d, IRON);
  d = rodZ(m - vec3(1.10, .12, 1.045), .070, .030, .01); d = min(d, rodZ(m - vec3(1.10, .12, 1.10), .050, .03, .01));
  d = min(d, rodZ(m - vec3(1.10, .12, 1.72), .048, .022, .008)); d = min(d, rodZ(m - vec3(1.10, .12, 2.22), .056, .05, .012));
  d = min(d, length(m - vec3(1.10, .12, 2.335)) - .058); d = min(d, length(m - vec3(1.10, .12, 2.41)) - .022);
  res = best(res, d, BRASS);
  d = max(length(m.xz - vec2(1.055, 2.22)) - .062 + .016 * smoothstep(.03, .0, abs(m.y)), abs(m.y) - .042); res = best(res, d, COPPER);
  res = best(res, rodY(m - vec3(1.055, 0, 2.22), .022, .06, .005), BRASS);
  // Steam: a pipe along the foot, up the right column to a small dome.
  d = rodX(p - vec3(0, .06, 1.075), .026, .56, .004);
  d = min(d, rodZ(p - vec3(1.20, .10, 1.42), .022, .42, .004)); d = min(d, length(p - vec3(1.20, .10, 1.84)) - .022);
  res = best(res, d, COPPER);
  vec3 q = p - vec3(1.20, .10, 0); d = 9.;
  for (int i = 0; i < 3; i++) d = min(d, rodZ(q - vec3(0, 0, 1.12 + .33 * float(i)), .036, .013, .004));
  d = min(d, rodZ(q - vec3(0, 0, 1.87), .044, .05, .01)); d = min(d, length(q - vec3(0, 0, 1.93)) - .042); d = min(d, rodZ(q - vec3(0, 0, 1.99), .012, .04, .003));
  vec3 fl = vec3(abs(p.x) - .30, p.y - .06, p.z - 1.075); d = min(d, rodX(fl, .042, .014, .004));
  res = best(res, d, BRASS);
  dialAt = vec3(0, -.10, 1.112); dialR = .098; needle = -.5;
  return gauge(res, p - dialAt, dialR);
}
#elif SCENE == 3  // the wheel that holds the glass
const vec3 AT = vec3(0); const vec2 SIZE = vec2(2.); const float PITCH = 0.;
vec2 map(vec3 p) {
  vec2 res = vec2(9, 0); float l = length(p.xz);
  float d = slab(max(gear(p.xz, 60., .94, .024), .80 - l), p.y, .045); res = best(res, d, BRASS);
  d = max(abs(l - .855) - .022, abs(p.y + .045) - .012); res = best(res, d, OLD);
  res = best(res, studs((p + vec3(0, .058, 0)).xzy, 24., .855, .013), BRASS);
  res = best(res, ringXZ(p + vec3(0, .035, 0), .800, .018), COPPER);
  // Caps of the glass, on lugs.
  vec3 m = vec3(p.xy, abs(p.z));
  res = best(res, rodZ(m - vec3(0, 0, .672), .345, .026, .01), BRASS);
  res = best(res, slab(gear(m.xy, 56., .30, .007), m.z - .715, .020), OLD);
  res = best(res, rodZ(m - vec3(0, 0, .645), .322, .010, .004), COPPER);
  res = best(res, sdBox(m - vec3(0, 0, .77), vec3(.085, .035, .05), .01), BRASS);
  vec3 r = vec3(abs(p.x) - .055, p.y + .037, abs(p.z) - .775); res = best(res, length(r) - .012, OLD);
  // Rods beside the glass, and spokes to a collar around its neck.
  m = vec3(abs(p.x), p.yz);
  res = best(res, rodZ(m - vec3(.355, 0, 0), .0135, .66, .003), COPPER);
  d = rodX(m - vec3(.43, 0, 0), .0125, .37, .003); res = best(res, d, COPPER);
  d = min(length(m - vec3(.355, 0, 0)) - .034, rodZ(p, .058, .026, .008)); d = min(d, rodX(m - vec3(.775, 0, 0), .030, .022, .006));
  res = best(res, d, BRASS);
  return best(res, ringXY(p, .058, .012), OLD);
}
#elif SCENE == 4  // the gears that turn it
const vec3 AT = vec3(0); const vec2 SIZE = vec2(.46); const float PITCH = 0.;
vec2 map(vec3 p) {
  vec2 res = vec2(9, 0); vec3 h = p.xzy; float s = PI / 3., a = atan(h.y, h.x); a -= s * (floor(a / s) + .5); float l = length(h.xy);
  float d = gear(p.xz, 12., .188, .026); d = max(d, .030 - length(vec2(l * cos(a) - .105, l * sin(a))));
  res = best(res, slab(d, p.y, .040), BRASS);
  res = best(res, rodY(p, .052, .062, .01), OLD);
  return best(res, rodY(p, .024, .078, .006), COPPER);
}
#endif

float march(vec3 o, vec3 d, out int mat) {
  float t = 0.; mat = -1;
  for (int i = 0; i < 240; i++) {
    vec2 r = map(o + d * t); float s = abs(r.x) * .85;
    if (s < .0006) { mat = int(r.y + .5); return t; }
    t += min(s, .5); if (t > 9.) return -1.;
  }
  return -1.;
}
vec3 normalAt(vec3 p) {
  vec2 e = vec2(.0012, -.0012);
  return normalize(e.xyy * map(p + e.xyy).x + e.yyx * map(p + e.yyx).x + e.yxy * map(p + e.yxy).x + e.xxx * map(p + e.xxx).x);
}
// The room as the metal mirrors it: one warm lamp, a pale window far behind the viewer, dark wood.
vec3 room(vec3 d) {
  vec3 c = mix(vec3(.10, .045, .018), vec3(.34, .20, .105), smoothstep(-.35, .75, d.z));
  c += vec3(1., .80, .52) * 9. * smoothstep(.86, .95, dot(d, KEY));
  c += vec3(1., .72, .42) * 1.5 * smoothstep(.45, .90, dot(d, KEY));
  float window = smoothstep(.12, .0, abs(d.x - .62) - .10) * smoothstep(.10, .0, abs(d.z - .12) - .38) * step(d.y, 0.);
  c += vec3(.95, .86, .74) * 1.7 * window;
  c += vec3(.75, .36, .13) * .55 * smoothstep(.25, .9, -d.z);
  return c;
}
vec3 dialPaint(vec3 p) {
  vec2 q = (p.xz - dialAt.xz) / dialR; float l = length(q), a = atan(q.x, q.y);
  vec3 c = mix(hex(0xf3e6c4), hex(0xcfae74), smoothstep(.55, 1., l));
  float s = 2. * PI / 20., k = a - s * round(a / s);
  float tick = step(abs(k) * l, .030) * step(.62, l) * step(l, .82) * step(abs(a), 2.45); c = mix(c, hex(0x2a1a0e), tick);
  c = mix(c, hex(0xa8281c), step(abs(l - .74), .06) * step(1.55, a) * step(a, 2.45) * (1. - tick));
  vec2 n = vec2(sin(needle * 2.), cos(needle * 2.)); float along = dot(q, n), side = abs(dot(q, vec2(n.y, -n.x)));
  c = mix(c, hex(0x1a100a), step(side, .055 * (1. - along * .75)) * step(-.2, along) * step(along, .74)); return mix(c, hex(0x8a5a20), step(l, .13));
}
vec4 render(vec2 px) {
  vec2 uv = (px / iResolution - .5) * SIZE;
  vec3 f = vec3(0, cos(PITCH), -sin(PITCH)), up = vec3(0, sin(PITCH), cos(PITCH));
  vec3 o = AT + vec3(uv.x, 0, 0) + up * uv.y - f * 4., d = f, sum = vec3(0), thr = vec3(1); bool seen = false;
  float alpha = 1.;
  for (int b = 0; b < 7; b++) {
    int mat; float t = march(o, d, mat);
    if (t < 0.) { if (!seen) return vec4(sum, alpha < 1. ? 1. - alpha : 0.); sum += thr * room(d); break; }
    vec3 p = o + d * t, n = normalAt(p); if (dot(n, d) > 0.) n = -n;
    seen = true;
    map(p);  // sets the dial
    vec3 al; float rough = .16; bool metal = true; float wear = fbm(p * 9. + float(SCENE) * 7., 4), fine = noise(p * 90.);
    if (mat == BRASS) { al = mix(vec3(.93, .64, .26), vec3(.50, .27, .085), smoothstep(.45, .75, wear)); rough = .11 + .18 * wear; }
    else if (mat == OLD) { al = mix(vec3(.52, .32, .13), vec3(.22, .12, .055), smoothstep(.40, .72, wear)); rough = .26; }
    else if (mat == COPPER) { al = mix(vec3(.93, .44, .25), vec3(.42, .15, .07), smoothstep(.45, .75, wear)); if (hash31(floor(p * 40.)) > 2.) al = vec3(0); al = mix(al, vec3(.22, .42, .34), .45 * smoothstep(.66, .80, fbm(p * 7. + 3., 4))); rough = .14 + .16 * wear; }
    else if (mat == IRON) { al = mix(vec3(.20, .17, .15), vec3(.26, .12, .06), smoothstep(.55, .75, wear)); rough = .30; }
    else if (mat == RED) { al = mix(vec3(.50, .045, .025), vec3(.26, .03, .02), wear); metal = false; rough = .12; }
    else if (mat == DIAL) { al = dialPaint(p); metal = false; rough = .03; }
    else { float g = fbm(vec3(p.x * 2., p.y * 24., p.z * 24.), 4); al = mix(hex(0x2c1409), hex(0x8a4c25), g); metal = false; rough = .14; }
    vec3 q = p + n * .0025;
    if (metal || rnd() < .05 + .6 * pow(1. - max(dot(-d, n), 0.), 5.)) {
      vec3 r = normalize(reflect(d, n) + rough * cosineDir(n) + (fine - .5) * .03); if (dot(r, n) < 0.) r = reflect(r, n);
      if (metal) thr *= al; o = q; d = r;
    } else {
      vec3 l = coneDir(KEY, .28); int m; float nl = dot(n, l);
      if (nl > 0. && march(q, l, m) < 0.) sum += thr * al * vec3(1., .82, .56) * 1.9 * nl;
      thr *= al; o = q; d = cosineDir(n);
    }
  }
  return vec4(min(sum, vec3(12)), 1);
}
