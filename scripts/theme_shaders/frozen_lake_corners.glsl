// The Frozen Lake's still lifes. SCENE 1: a lantern in the snow with a sprig of rowan and a cone.
// SCENE 2: chess pieces carved from lake ice. Pixels that see only sky are transparent.
#include "common.glsl"
const int SNOW = 0, IRON = 1, GLASS = 2, WAX = 3, FLAME = 4, ICE = 5, NEEDLE = 6, BERRY = 7, TWIG = 8, CONE = 9;
#if SCENE == 1
const vec3 SUN = normalize(vec3(-.45, -.30, .52));
#else
const vec3 SUN = normalize(vec3(.62, .30, .46));
#endif
const vec3 SUN_COLOR = vec3(1.0, .86, .70) * 2.9;

float ground(vec2 p) {
  // A drift that falls off on all sides, so that its edge is the picture's edge.
#if SCENE == 1
  vec2 q = (p - vec2(-.75, .1)) / vec2(1.75, 1.5);
#else
  vec2 q = (p - vec2(.75, .1)) / vec2(1.80, 1.5);
#endif
  float h = .34 * exp(-pow(dot(q, q), 1.5) * .9) - .10;
  h += .10 * (fbm(p * 1.3 + 3., 4) - .5) + .020 * (fbm(p * 6., 3) - .5) + .006 * fbm(p * 26., 2);
#if SCENE == 1
  h += .07 * exp(-pow(length(p) - .52, 2.) * 40.) ;
#else
  h += .05 * exp(-pow(length(p - vec2(.35, .25)) - .40, 2.) * 50.) + .06 * exp(-pow(length(p - vec2(-.55, -.15)) - .30, 2.) * 60.);
#endif
  return h;
}
vec2 best(vec2 a, float d, int m) { return d < a.x ? vec2(d, m) : a; }

#if SCENE == 1
const float Z0 = .16;  // the lantern's foot
const float TILT = -.045;
vec3 toLantern(vec3 p) { p.z -= Z0; p.xz *= rot(TILT); p.xy *= rot(.42); return p; }
float roof(vec3 p, float grow) {
  float w = mix(.50, .15, clamp((p.z - 1.36) / .34, 0., 1.)) + grow;
  return max(max(abs(p.x), abs(p.y)) - w, abs(p.z - 1.53) - .17 - grow) * .7;
}
vec2 lantern(vec3 p) {
  vec3 q = toLantern(p); vec2 res = vec2(9, 0);
  float outer = sdBox(q - vec3(0, 0, .8), vec3(.55, .55, 1.4), .1);
  if (outer > .5) return vec2(outer - .3, IRON);
  float d = sdBox(q - vec3(0, 0, .07), vec3(.46, .46, .07), .02);
  d = min(d, sdBox(q - vec3(0, 0, .17), vec3(.41, .41, .04), .015));
  d = min(d, sdBox(q - vec3(0, 0, 1.30), vec3(.43, .43, .045), .015));
  vec2 c = abs(q.xy) - .355;
  d = min(d, max(length(max(abs(c) - .026, 0.)) - .008, abs(q.z - .74) - .56));
  // Bars across the panes.
  vec2 a = abs(q.xy); float face = max(a.x, a.y), along = min(a.x, a.y);
  d = min(d, max(max(abs(face - .37) - .012, min(abs(along) - .010, abs(q.z - .93) - .010)), max(abs(q.z - .74) - .56, along - .37)));
  d = min(d, max(roof(q, 0.), -roof(q + vec3(0, 0, .03), 0.)));
  d = min(d, sdBox(q - vec3(0, 0, 1.735), vec3(.17, .17, .035), .012));
  d = min(d, sdRod(vec2(length(q.xy), q.z - 1.82), .10, .07, .02));
  d = min(d, length(q - vec3(0, 0, 1.90)) - .06);
  vec3 h = q - vec3(0, 0, 2.02); h.yz *= rot(.35);
  d = min(d, length(vec2(length(h.xz) - .15, h.y)) - .020);
  res = best(res, d, IRON);
  float pane = max(abs(face - .362) - .006, max(along - .34, abs(q.z - .74) - .55));
  res = best(res, pane, GLASS);
  // The candle, with wax that ran down.
  float r = length(q.xy), t = atan(q.y, q.x);
  float run = .012 * smoothstep(.4, .9, noise(vec2(t * 3.5, 2.)) ) * smoothstep(.25, .65, q.z);
  float wax = sdRod(vec2(r - run, q.z - .44), .135, .25, .035);
  wax = smax(wax, -(length(q - vec3(0, 0, .74)) - .11), .03);
  res = best(res, wax, WAX);
  res = best(res, sdSeg(q, vec3(0, 0, .63), vec3(.01, 0, .75), .007), IRON);
  vec3 f = q - vec3(.012, 0, .84); float fz = (f.z + .10) / .24;
  float flame = (length(f.xy) - .042 * sin(PI * pow(clamp(fz, 0., 1.), .55)) - .001);
  res = best(res, max(flame, abs(f.z - .02) - .12) * .6, FLAME);
  // Snow on the roof, the foot and the cap.
  vec3 s = q - vec3(-.02, .02, 0); float n = fbm(p * 3.2, 3);
  float cap = max(roof(s - vec3(0, 0, .045 + .10 * n), .012 + .035 * n), -roof(q, -.004));
  cap = max(cap, -(q.z - 1.37 - .05 * noise(p.xy * 9.)));
  cap = smin(cap, length((q - vec3(0, 0, 1.80)) / vec3(1.45, 1.45, .62)) - .135, .05);
  cap = min(cap, length((q - vec3(0, 0, 1.95)) / vec3(1., 1., .7)) - .058);
  float sill = max(sdBox(q - vec3(0, 0, .215), vec3(.45, .45, .045 + .05 * n), .04), .36 - face);
  res = best(res, min(cap, sill) * .75, SNOW);
  return res;
}
// Fir twigs with frost, rowan berries and a cone lying in front.
vec2 sprig(vec3 p) {
  vec2 res = vec2(9, 0);
  float outer = length((p - vec3(-1.05, -.52, .30)) / vec3(1.25, .85, .5)) - 1.; 
  if (outer > .35) return vec2(outer * .5, NEEDLE);
  for (int k = 0; k < 5; k++) {
    float f = float(k), an = 2.55 + (f - 2.) * .42 + .2 * hash1(f);
    vec3 a = vec3(-.52, -.42 - .06 * f, .27 + .03 * f), dir = normalize(vec3(cos(an), sin(an) * .75 - .10, .10 + .10 * hash1(f + 4.)));
    float L = .92 + .3 * hash1(f + 9.);
    vec3 q = p - a; float x = dot(q, dir);
    q.z += .16 * x * x;
    vec3 side = normalize(cross(dir, vec3(0, 0, 1))), up = cross(side, dir);
    float y = dot(q, side), z = dot(q, up), w = clamp(x / L, 0., 1.);
    res = best(res, max(length(vec2(y, z)) - .016 * (1.2 - w), abs(x - L * .5) - L * .5), TWIG);
    // Needles sweep forward on both sides, in three tiers.
    float reach = .17 * (1. - .55 * w) * smoothstep(-.02, .10, x);
    float xs = x - abs(y) * .85, id = floor(xs / .022), u = (fract(xs / .022) - .5) * .022;
    float lift = (hash21(vec2(id, f * 7. + step(0., y))) - .35) * .55;
    float nd = length(vec2(u * .76, z - abs(y) * lift)) - .0052 * (1. - .5 * abs(y) / reach);
    nd = max(nd, max(abs(y) - reach * (.75 + .5 * hash21(vec2(id, f + 3.))), abs(x - L * .5) - L * .5));
    res = best(res, nd * .55, NEEDLE);
  }
  for (int k = 0; k < 11; k++) {
    float f = float(k); vec3 c = vec3(-.62 + .30 * (hash1(f) - .5), -.66 + .24 * (hash1(f + 20.) - .5), .40 + .10 * hash1(f + 40.));
    float d = length(p - c) - .052;
    res = best(res, d, BERRY);
    float capd = max(length(p - c - vec3(0, 0, .012)) - .056, -(p.z - c.z - .022 - .012 * noise(p * 40.)));
    res = best(res, capd * .8, SNOW);
    res = best(res, sdSeg(p, c, vec3(-.52, -.52, .40), .006), TWIG);
  }
  // Fir cone: scales in a spiral.
  vec3 q = p - vec3(.36, -.90, .265); q.xy *= rot(.55); q.xz *= rot(.10);
  float l = q.x / .24;
  if (abs(l) < 1.6 && length(q.yz) < .3) {
    float R = .115 * sqrt(max(1. - pow(abs(l * .94 + .06), 2.4), 0.)) + .01, r = length(q.yz), t = atan(q.z, q.y);
    float row = q.x / .040, i = floor(row), tt = (t + i * 2.4) / (2. * PI) * 7.; vec2 g = vec2(fract(row) - .5, fract(tt) - .5);
    float scale = .036 * smoothstep(.62, .12, length(g * vec2(.9, 1.) - vec2(.16, 0)));
    float d = max(r - R - scale * smoothstep(0., .06, R), abs(q.x) - .245);
    res = best(res, d * .45, CONE);
    float capd = max(r - R - .040 - .015 * noise(p * 14.), -(q.z - .085 - .05 * noise(p.xy * 13.)));
    res = best(res, capd * .7, SNOW);
  }
  return res;
}
vec2 solid(vec3 p) { vec2 a = lantern(p), b = sprig(p); return b.x < a.x ? b : a; }
#else

// Staunton pieces, as a polyline (radius, height) turned around the axis.
float turned(vec3 p, vec2 v[14], int n) {
  vec2 q = vec2(length(p.xy), p.z); float d = 1e9, s = 1.;
  for (int i = 0; i < n; i++) {
    vec2 a = v[i], b = v[(i + 1) % n], e = b - a, w = q - a; 
    vec2 c = w - e * clamp(dot(w, e) / max(dot(e, e), 1e-6), 0., 1.);
    // The axis is inside, not a surface.
    if (!(a.x <= 0. && b.x <= 0.)) d = min(d, dot(c, c));
    bvec3 k = bvec3(q.y >= a.y, q.y < b.y, e.x * w.y > e.y * w.x);
    if (all(k) || all(not(k))) s = -s;
  }
  return s * sqrt(d);
}
float king(vec3 p) {
  float b = sdRod(vec2(length(p.xy), p.z - .5), .24, .58, .0); if (b > .15) return b;
  vec2 v[14] = vec2[14](vec2(0, 0), vec2(.215, 0), vec2(.22, .05), vec2(.18, .085), vec2(.185, .115), vec2(.125, .16), vec2(.090, .30), vec2(.075, .56), vec2(.135, .59), vec2(.135, .615), vec2(.085, .64), vec2(.135, .82), vec2(.10, .85), vec2(0, .87));
  float d = turned(p, v, 14) - .010;
  float c = min(sdBox(p - vec3(0, 0, .935), vec3(.020, .020, .080), .008), sdBox(p - vec3(0, 0, .950), vec3(.058, .020, .020), .008));
  return smin(d, c, .02);
}
float pawn(vec3 p) {
  float b = sdRod(vec2(length(p.xy), p.z - .28), .24, .34, .0); if (b > .15) return b;
  vec2 v[14] = vec2[14](vec2(0, 0), vec2(.195, 0), vec2(.20, .045), vec2(.16, .075), vec2(.165, .10), vec2(.11, .145), vec2(.070, .24), vec2(.056, .325), vec2(.115, .345), vec2(.115, .365), vec2(.06, .385), vec2(.03, .40), vec2(0, .42), vec2(0, .2));
  return smin(turned(p, v, 14) - .008, length(p - vec3(0, 0, .455)) - .098, .02);
}
// The knight's head is a picture of its distance field (iTex1), cut from a slab that thins upward.
float knight(vec3 p) {
  float b = sdBox(p - vec3(0, 0, .37), vec3(.26, .24, .42), .0); if (b > .15) return b;
  vec2 v[14] = vec2[14](vec2(0, 0), vec2(.205, 0), vec2(.21, .05), vec2(.172, .08), vec2(.178, .11), vec2(.135, .15), vec2(.12, .19), vec2(0, .20), vec2(0, .1), vec2(0, .1), vec2(0, .1), vec2(0, .1), vec2(0, .1), vec2(0, .1));
  float foot = turned(p, v, 8) - .008;
  vec2 uv = vec2(p.x / .64 + .5, (p.z - .10) / .64);
  vec4 h = texture(iTex1, clamp(uv, .002, .998));
  float side = h.r * .64, w = .118 - .055 * smoothstep(.25, .70, p.z) + .030 * h.g;
  vec2 e = vec2(side, abs(p.y) - w) + .040;
  float head = length(max(e, 0.)) + min(max(e.x, e.y), 0.) - .040;
  return smin(foot, head * .85, .035);
}
float iceSdf(vec3 p) {
  vec3 a = p - vec3(.42, .22, .20); a.xz *= rot(-.02);
  float d = king(a / 1.72) * 1.72;
  vec3 b = p - vec3(-.50, -.12, .19); b.xy *= rot(.38);
  d = min(d, knight(b / 1.62) * 1.62);
  vec3 c = p - vec3(.10, -.86, .20); c.yz *= rot(1.42); c.xy *= rot(.3);
  c = p - vec3(.98, -.62, .13); c.xz *= rot(.05);
  d = min(d, pawn(c / 1.35) * 1.35);
  // Hand carved, then melted a little by the sun.
  return d + .010 * (noise(p * 7.) - .5) + .0045 * (noise(p * 19.) - .5);
}
vec2 solid(vec3 p) { return vec2(iceSdf(p) * .8, ICE); }
#endif
#if SCENE == 2
bool iceLit(vec3 q) { return iceSdf(q) < -.02 && fbm(q * vec3(3., 3., 2.) + 5., 4) > .47; }
#else
bool iceLit(vec3 q) { return false; }
#endif

vec2 map(vec3 p) {
  vec2 r = solid(p);
  if (r.y != float(SNOW)) return best(r, (p.z - ground(p.xy)) * .75, SNOW);
  return vec2(min(r.x, (p.z - ground(p.xy)) * .75), SNOW);
}
float march(vec3 o, vec3 d, float side, out int mat, bool noGlass) {
  float t = 0.; mat = -1;
  for (int i = 0; i < 260; i++) {
    vec3 p = o + d * t;
    if ((p.z > 2.6 && d.z > 0.) || p.z < -.6 || t > 12.) return -1.;
    vec2 r = map(p); float s = abs(r.x);
    if (s < .0005 + .0002 * t) {
      if (noGlass && int(r.y + .5) == GLASS) { t += .02; continue; }
      mat = int(r.y + .5); return t;
    }
    t += s;
  }
  return -1.;
}
vec3 normalAt(vec3 p, float h) {
  vec2 e = vec2(h, -h);
  return normalize(e.xyy * map(p + e.xyy).x + e.yyx * map(p + e.yyx).x + e.yxy * map(p + e.yxy).x + e.xxx * map(p + e.xxx).x);
}
vec3 sky(vec3 d) {
  float h = d.z;
  vec3 c = mix(vec3(1.15, 1.05, .98), vec3(.62, .86, 1.12), smoothstep(-.05, .55, h));
  // The dark forest on the shore: what gives the ice its drawing.
  float wood = smoothstep(.16, .10, h - .05 * sin(atan(d.y, d.x) * 9.)) * smoothstep(-.12, -.02, h);
  c = mix(c, vec3(.07, .22, .29), wood * .85);
  if (h < -.02) c = vec3(.62, .82, .95);
  float s = max(dot(d, SUN), 0.);
  return c + vec3(1., .8, .55) * (.8 * pow(s, 12.) + 9. * smoothstep(.9965, .9985, s));
}

vec4 render(vec2 px) {
  vec2 uv = (px - .5 * iResolution) / iResolution.y;
#if SCENE == 1
  vec3 at = vec3(-.22, 0, 1.02), o = at + vec3(.25, -8.2, 1.75); float zoom = 3.15;
#else
  vec3 at = vec3(.20, 0, .84), o = at + vec3(-.35, -8.2, 1.95); float zoom = 3.05;
#endif
  vec3 f = normalize(at - o), rgt = normalize(cross(f, vec3(0, 0, 1))), up = cross(rgt, f);
  vec3 d = normalize(f * 8.4 + (rgt * uv.x + up * uv.y) * zoom), sum = vec3(0), thr = vec3(1);
  float alpha = 1.; bool inside = false, seen = false;
  for (int b = 0; b < 12; b++) {
    int mat; float t = march(o, d, 1., mat, false);
    if (t < 0.) {
      if (!seen) return vec4(0);  // straight past everything
      sum += thr * sky(d); break;
    }
    vec3 p = o + d * t;
    if (inside) thr *= exp(-t * vec3(1.25, .30, .17) * 1.25);
    if (mat == ICE) {
      vec3 n = normalAt(p, .003); seen = true;
      // Frost lies on what faces up, and in the folds.
      float frost = smoothstep(.55, .95, n.z + .55 * (fbm(p * 9., 4) - .5)) * .92 + .16 * smoothstep(.52, .70, fbm(p * 5., 4));
      if (!inside && rnd() < frost) {
        vec3 l = coneDir(SUN, .03); int m; float nl = dot(n, l) * .8 + .2;
        vec3 al = vec3(.93, .965, .99);
        if (nl > 0. && march(p + n * .004, l, 1., m, true) < 0.) sum += thr * al * SUN_COLOR * nl;
        thr *= al; o = p + n * .004; d = cosineDir(n); continue;
      }
      n = normalize(n + (vec3(noise(p * 31.), noise(p * 31. + 9.), noise(p * 31. + 19.)) - .5) * .05);
      float ior = inside ? 1.31 : 1. / 1.31; vec3 m_ = inside ? -n : n;
      float c = max(dot(-d, m_), 0.), F = .018 + .982 * pow(1. - c, 5.);
      vec3 T = refract(d, m_, ior);
      if (dot(T, T) < .5 || rnd() < F) { d = reflect(d, m_); o = p + m_ * .004; }
      else { d = T; o = p - m_ * .004; inside = !inside; }
      // Milky veils in the middle of the block scatter some of the light.
      if (inside && rnd() < .13) { vec3 q = o + d * .05; if (iceLit(q)) { sum += thr * vec3(.70, .90, 1.0) * .62; break; } }
      continue;
    }
    if (inside) { inside = false; }
    vec3 n = normalAt(p, .002); if (dot(n, d) > 0.) n = -n;
    if (mat == GLASS) {
      seen = true;
      float F = .05 + .95 * pow(1. - abs(dot(d, n)), 5.);
      float rime = smoothstep(.36, .58, fbm(p * 7., 5) + .55 * smoothstep(.75, .35, p.z)) * .75;
      if (rnd() < F) { d = reflect(d, n); o = p + n * .01; continue; }
      if (rnd() < rime * .6) { sum += thr * (vec3(.75, .84, .92) * .34 + vec3(1., .50, .16) * .62 * exp(-3.2 * abs(p.z - .95))); thr *= vec3(1.0, .93, .84); d = cosineDir(rnd() < .75 ? -n : n); o = p + d * .02; continue; }
      thr *= vec3(.97, .98, .97); o = p + d * .016; continue;
    }
    if (mat == FLAME) { seen = true; sum += thr * mix(vec3(9., 2.6, .35), vec3(16., 8.6, 2.0), smoothstep(.93, 1.02, p.z)); break; }
    if (!seen) {
      seen = true;
      // The drift ends in the bank of the page's picture: fade its rim out.
      if (mat == SNOW && p.z < .45) alpha = smoothstep(.0, .13, p.z + .05 * fbm(p.xy * 5., 3) - .02);
      if (alpha <= 0.) return vec4(0);
    }
    vec3 al; float gloss = 0.;
    if (mat == SNOW) { al = vec3(.94, .96, .985); n = normalize(n + (vec3(noise(p * 55.), noise(p * 55. + 7.), .5) - .5) * .28); if (b == 0 && hash31(floor(p * 170.)) > .9985) sum += vec3(1.3); }
    else if (mat == IRON) { float w = fbm(p * 14., 4); al = mix(vec3(.030, .034, .040), vec3(.10, .085, .075), smoothstep(.5, .75, w)); al = mix(al, vec3(.75, .84, .90), .55 * smoothstep(.60, .74, fbm(p * 10. + 4., 4))); gloss = .10; }
    else if (mat == WAX) { al = vec3(.95, .87, .72); sum += thr * vec3(1.0, .42, .10) * 1.7 * smoothstep(.40, .95, p.z); }
    else if (mat == NEEDLE) { al = mix(vec3(.045, .13, .10), vec3(.13, .25, .15), noise(p * 60.)); al = mix(al, vec3(.86, .93, .96), .85 * smoothstep(.30, .85, n.z * .55 + .75 * noise(p * 23.))); }
    else if (mat == BERRY) { al = mix(vec3(.66, .035, .025), vec3(.80, .09, .03), noise(p * 11.)); gloss = .06; }
    else if (mat == CONE) { al = mix(vec3(.13, .065, .035), vec3(.36, .21, .12), noise(p * 34.)); }
    else al = vec3(.17, .11, .075);
    vec3 q = p + n * .003;
    if (gloss > 0. && rnd() < gloss + .5 * pow(1. - max(dot(-d, n), 0.), 5.)) { o = q; d = normalize(reflect(d, n) + .22 * cosineDir(n)); thr *= .9; continue; }
    vec3 l = coneDir(SUN, .03); int m; float nl = dot(n, l); if (mat == SNOW) nl = nl * .85 + .15;
    if (nl > 0. && march(q, l, 1., m, true) < 0.) sum += thr * al * SUN_COLOR * nl;
#if SCENE == 1
    // The candle's own light, sampled directly.
    vec3 fl = vec3(.0, .0, 1.0) + (vec3(rnd(), rnd(), rnd()) - .5) * vec3(.06, .06, .16); vec3 L = fl - q; float r2 = dot(L, L); L /= sqrt(r2);
    float cl = dot(n, L); if (mat == SNOW) cl = cl * .85 + .15;
    if (cl > 0. && mat != WAX) { int m3; float tt = march(q, L, 1., m3, true); if (tt < 0. || m3 == FLAME || tt > sqrt(r2) - .14) sum += thr * al * vec3(1.0, .50, .17) * 2.3 * cl / (r2 + .05); }
#endif
    thr *= al; if (b > 2) { float k = max(thr.r, max(thr.g, thr.b)); if (rnd() > k) break; thr /= k; }
    o = q; d = cosineDir(n);
  }
  return vec4(min(sum, vec3(14)) * alpha, alpha);
}
