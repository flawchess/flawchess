// The Zen Garden's writing table, for the lower right page corner: a sheet with fresh calligraphy
// (iTex1, ink in r and the seal in g), an ink stone, a brush on its rest, and a pawn as the weight.
#include "common.glsl"

const vec3 SUN = normalize(vec3(-.66, -.42, .62));  // as in zen_temple.glsl
const vec3 SUN_COLOR = vec3(1.0, .84, .64) * 3.0;
const int SAND = 0, WOOD = 1, PAPER = 2, SLATE = 3, INK = 4, BAMBOO = 5, HAIR = 6, CLAY = 7, FELT = 8, STICK = 9;
const float TOP = .92;  // of the table
vec2 best(vec2 a, float d, int m) { return d < a.x ? vec2(d, m) : a; }

float rake(vec2 p) { return .022 * pow(.5 + .5 * cos(2. * PI * (length(p * vec2(.72, 1.)) + .05 * texture(iTex0, p * .05).r) / .19), .8) + .010 * (texture(iTex0, p * .7).b - .5); }
vec3 toPaper(vec3 p) { p -= vec3(-.50, -.02, TOP); p.xy *= rot(.07); return p; }
vec3 toStone(vec3 p) { p -= vec3(.98, .20, TOP); p.xy *= rot(-.10); return p; }
const vec2 PAPER_HALF = vec2(.62, .62);
float sheet(vec2 q) { return .012 + .035 * smoothstep(.42, .66, q.x) * smoothstep(-.2, -.66, q.y) + .010 * smoothstep(.5, .62, -q.x) + .003 * sin(q.x * 7. + q.y * 4.); }
float brushSdf(vec3 p, out float along) {
  vec3 a = vec3(1.62, -.36, TOP + .055), b = vec3(.42, -.52, TOP + .165), q = p - a, d = b - a; float l = length(d); d /= l;
  along = dot(q, d) / l; float r = length(q - d * clamp(dot(q, d), 0., l));
  return r - (along > .80 ? .046 * sqrt(max(0., 1. - pow((along - .80) / .20, 1.6))) + .001 : .036 - .006 * along + .006 * smoothstep(.03, .0, abs(along - .79)));
}
float pawn(vec3 p) {
  float r = length(p.xy), z = p.z;
  float w = z < .05 ? .115 : z < .09 ? .098 : .045 + .055 * exp(-(z - .09) * 14.);
  float d = max(r - w, abs(z - .13) - .13);
  d = smin(d, sdRod(vec2(r, z - .265), .072, .012, .008), .012);
  return min(d, length(p - vec3(0, 0, .335)) - .073) * .8;
}
vec2 map(vec3 p) {
  vec2 res = vec2((p.z - rake(p.xy)) * .8, SAND);
  // The table: one thick board with turned-up ends, on two panels.
  vec3 q = p - vec3(.12, 0, 0);
  res = best(res, sdBox(q - vec3(0, 0, TOP - .055), vec3(1.78, .84, .055), .018), WOOD);
  res = best(res, sdBox(vec3(abs(q.x) - 1.75, q.y, q.z - TOP - .035), vec3(.045, .84, .05), .025), WOOD);
  float leg = sdBox(vec3(abs(q.x) - 1.42, q.y, q.z - .43), vec3(.055, .70, .43), .015);
  leg = max(leg, -(length(vec2(q.y, (q.z - .02) * .9)) - .40)); res = best(res, leg, WOOD);
  res = best(res, sdBox(q - vec3(0, 0, .70), vec3(1.42, .035, .085), .012), WOOD);
  // A felt under the sheet, then the sheet, with a corner that curls.
  vec3 s = toPaper(p); res = best(res, sdBox(s - vec3(0, 0, .005), vec3(PAPER_HALF + .07, .006), .004), FELT);
  res = best(res, max(abs(s.z - sheet(s.xy)) - .003, sdBox2(s.xy, PAPER_HALF, .003)) * .7, PAPER);
  res = best(res, pawn(p - vec3(-.98, .44, TOP + .012)), SLATE);
  // The ink stone: a slope that runs into a well.
  vec3 k = toStone(p);
  float stone = sdBox(k - vec3(0, 0, .075), vec3(.30, .42, .075), .03);
  float slope = .125 - .085 * smoothstep(.0, .34, k.y); stone = smax(stone, -max(sdBox2(k.xy, vec2(.235, .355), .09), slope - k.z), .012);
  res = best(res, stone, SLATE);
  res = best(res, max(sdBox2(k.xy, vec2(.24, .36), .09), abs(k.z - .066) - .004), INK);
  // The ink stick leans on its rim.
  vec3 i = p - vec3(1.47, .30, TOP + .055); i.xy *= rot(-.25); i.xz *= rot(.12); res = best(res, sdBox(i, vec3(.065, .24, .038), .010), STICK);
  float along; float b = brushSdf(p, along); res = best(res, b, along > .80 ? HAIR : BAMBOO);
  // The rest: five little peaks of glazed clay.
  vec3 m = p - vec3(.66, -.485, TOP); m.xy *= rot(.13 + PI / 2.);
  float peaks = .065 + .055 * abs(cos(m.x * 15.)) + .03 * exp(-m.x * m.x * 60.); peaks -= .05 * smoothstep(.045, .0, abs(m.x - .02));
  res = best(res, max(sdBox2(m.xy, vec2(.20, .038), .03), abs(m.z - .5 * peaks) - .5 * peaks) * .6, CLAY);
  return res;
}
float march(vec3 o, vec3 d, float tmax, out int mat) {
  float t = 0.; mat = -1; if (o.z > 1.6 && d.z < 0.) t = (1.6 - o.z) / d.z;
  for (int i = 0; i < 190; i++) {
    vec3 p = o + d * t; if (p.z > 1.6 && d.z > 0.) return -1.;
    vec2 r = map(p); if (r.x < .0006 + .00012 * t) { mat = int(r.y + .5); return t; }
    t += r.x; if (t > tmax) return -1.;
  }
  return -1.;
}
vec3 normalAt(vec3 p) {
  const vec2 e = vec2(.0018, -.0018);
  return normalize(e.xyy * map(p + e.xyy).x + e.yyx * map(p + e.yyx).x + e.yxy * map(p + e.yxy).x + e.xxx * map(p + e.xxx).x);
}
vec3 sky(vec3 d) { return mix(vec3(1.25, 1.12, .94), vec3(.80, .92, 1.0), smoothstep(-.1, .8, d.z)); }

vec4 render(vec2 px) {
  vec2 uv = (px - .5 * iResolution) / iResolution.y;
  vec3 at = vec3(.12, -.10, .62), o = at + vec3(-.9, -7.4, 4.9);
  vec3 f = normalize(at - o), rgt = normalize(cross(f, vec3(0, 0, 1))), up = cross(rgt, f);
  vec3 d = normalize(f * 9. + (rgt * uv.x + up * uv.y) * 4.7), sum = vec3(0), thr = vec3(1); float alpha = 1.;
  for (int b = 0; b < 5; b++) {
    int mat; float t = march(o, d, 24., mat);
    if (t < 0.) { if (b == 0) return vec4(0); sum += thr * sky(d); break; }
    vec3 p = o + d * t, n = normalAt(p), al; float gloss = 0.; if (dot(n, d) > 0.) n = -n;
    if (b == 0 && mat == SAND) {
      // The gravel runs out into the gravel of the page's picture.
      alpha = 1. - smoothstep(.72, 1.0, length((p.xy - vec2(.1, .05)) / vec2(2.25, 1.65)) + .10 * (texture(iTex0, p.xy * .11).r - .5));
      if (alpha <= 0.) return vec4(0);
    }
    if (mat == SAND) { float g = hash21(floor(p.xy * 85.)); al = mix(hex(0xe4dac4), hex(0xf6efdf), g); if (g > .95) al *= .66; n = normalize(n + (vec3(noise(p * 90.), noise(p * 90. + 9.), .5) - .5) * .4); }
    else if (mat == WOOD) {
      bool legs = p.z < TOP - .115; vec3 q = legs ? p.zyx : p; float ring = texture(iTex0, vec2(q.x * .035, q.y * .55)).g, fib = texture(iTex0, vec2(q.x * .06, q.y * 2.3) + .3).b;
      al = mix(hex(0x5a3019), hex(0x9a6238), smoothstep(.25, .75, ring)) * (.62 + .75 * fib); gloss = .05;
    } else if (mat == PAPER) {
      vec2 q = toPaper(p).xy; vec4 w = texture(iTex1, clamp(q / PAPER_HALF * .5 + .5, 0., 1.));
      al = vec3(.90, .865, .78) * (.94 + .1 * texture(iTex0, q * .9).b); al = mix(al, vec3(.018, .017, .017), w.r); al = mix(al, vec3(.60, .055, .03), w.g);
    } else if (mat == SLATE) { al = mix(vec3(.030, .034, .038), vec3(.075, .080, .084), fbm(p * 9., 4)); gloss = .06; }
    else if (mat == INK) { al = vec3(.006); gloss = .10; n = vec3(0, 0, 1); }
    else if (mat == BAMBOO) { float a; brushSdf(p, a); al = mix(hex(0xc79a55), hex(0xe2c183), noise(vec2(a * 9., atan(n.y, n.z) * 9.))); al *= 1. - .5 * smoothstep(.008, .0, abs(fract(a * 3.6) - .5) * .28); if (a > .765) al = vec3(.03); gloss = .06; }
    else if (mat == HAIR) { float a; brushSdf(p, a); al = mix(vec3(.62, .50, .36), vec3(.016), smoothstep(.83, .90, a + .02 * noise(p * 70.))); gloss = .03; }
    else if (mat == CLAY) { al = mix(vec3(.30, .47, .44), vec3(.48, .62, .56), noise(p * 14.)); gloss = .07; }
    else if (mat == FELT) al = vec3(.075, .12, .10);
    else { al = vec3(.022); vec3 i = p - vec3(1.47, .30, TOP + .055); i.xy *= rot(-.25); if (abs(i.x) < .030 && abs(i.y) < .17 && n.z > .7) al = mix(al, vec3(.62, .43, .13), step(.45, noise(i.xy * vec2(70., 45.)))); gloss = .04; }
    vec3 q = p + n * .003;
    if (gloss > 0. && rnd() < gloss + .6 * pow(1. - max(dot(-d, n), 0.), 5.)) { o = q; d = normalize(reflect(d, n) + (mat == INK ? .01 : .16) * cosineDir(n)); continue; }
    vec3 l = coneDir(SUN, .02); float nl = dot(n, l); int m;
    if (nl > 0. && march(q, l, 9., m) < 0.) sum += thr * al * SUN_COLOR * nl;
    thr *= al; o = q; d = cosineDir(n);
  }
  return vec4(min(sum, vec3(8)), 1) * alpha;
}
