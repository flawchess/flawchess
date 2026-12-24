// The Frozen Lake on a clear winter morning. SCENE: 0 the page's landscape, 3 the board of snow and
// ice, 4 the board of the mini boards. The still lifes are in frozen_lake_corners.glsl. Meters.
#include "common.glsl"

// Half an hour after sunrise: the peaks and the snow on the boughs glow, the shade is blue.
const vec3 SUN = normalize(vec3(-.74, .40, .27));
const vec3 SUN_COLOR = vec3(1.0, .70, .47) * 4.7;

vec3 sky(vec3 d) {
  float h = max(d.z, 0.);
  vec3 c = mix(vec3(1.62, 1.02, .70), vec3(1.14, .88, .96), smoothstep(.0, .13, h));
  c = mix(c, vec3(.56, .78, 1.12), smoothstep(.08, .34, h)); c = mix(c, vec3(.22, .48, .98), smoothstep(.26, .85, h));
  float s = max(dot(normalize(vec3(d.xy, max(d.z, 0.))), SUN), 0.);
  c += vec3(1., .62, .30) * (.75 * pow(s, 7.) + .35 * pow(s, 40.));
  // High, thin cloud, drawn out by the wind.
  vec2 q = d.xy / (h + .10);
  float cl = fbm(vec2(q.x * .55 + .25 * q.y, q.y * 1.5) + 4. + .5 * fbm(q * 1.3, 3), 6);
  c *= 1.35;
  return mix(c, mix(vec3(2.25, 1.46, 1.10), vec3(1.80, 1.62, 1.62), smoothstep(.05, .45, h)), .74 * smoothstep(.47, .74, cl) * smoothstep(.02, .22, h));
}

#if SCENE == 0
const int SNOW = 1, TREE = 3;
const float EYE = 2.1;

// ---- mountains: noise that is damped where it is already steep, which leaves sharp ridges
vec3 noised(vec2 p) {
  vec2 i = floor(p), f = fract(p), u = f * f * f * (f * (f * 6. - 15.) + 10.), du = 30. * f * f * (f * (f - 2.) + 1.);
  float a = hash21(i), b = hash21(i + vec2(1, 0)), c = hash21(i + vec2(0, 1)), d = hash21(i + vec2(1, 1));
  return vec3(a + (b - a) * u.x + (c - a) * u.y + (a - b - c + d) * u.x * u.y, du * (vec2(b - a, c - a) + (a - b - c + d) * u.yx));
}
const vec2 HILL_AT = vec2(21.3, 6.1);
float hills(vec2 p, int n) {
  vec2 q = p * .00125 + HILL_AT, dd = vec2(0); float a = 0., b = 1.;
  for (int i = 0; i < n; i++) {
    vec3 v = noised(q); dd += v.yz;
    float ridge = 1. - abs(2. * v.x - 1.);
    a += b * mix(v.x, ridge * ridge, .42) / (1. + dot(dd, dd) * .50);
    b *= .50; q = mat2(1.6, 1.2, -1.2, 1.6) * q;
  }
  float far = smoothstep(420., 2300., p.y);
  // The valley: low in the middle, so that the sky stays open behind the page's title.
  float side = smoothstep(0., .62, abs(p.x / max(p.y, 1.) + .02));
  return far * (a * 930. * (.36 + .62 * side) - 120.) + 24. * smoothstep(380., 700., p.y) - 3.;
}
float marchHills(vec3 o, vec3 d, float t, float tmax, int n) {
  for (int i = 0; i < 170; i++) {
    vec3 p = o + d * t; float h = p.z - hills(p.xy, n);
    if (h < .0012 * t) return t;
    t += max(h * .42, .0015 * t);
    if (t > tmax || (p.z > 1500. && d.z > 0.)) break;
  }
  return -1.;
}

// ---- near trees: spruces under snow
const int N_TREES = 15;
// x, y, height, which picture (negative: mirrored)
const vec4 TREES[15] = vec4[15](
  vec4(-10.3, 17.4, 14.5, 1.), vec4(-13.6, 22., 18.5, -2.), vec4(-12.2, 29., 15., 3.), vec4(-18.5, 33., 21., -5.), vec4(-7.7, 13.1, 3.4, 2.), vec4(-7.9, 14.6, 5.4, -3.),
  vec4(-17.5, 47., 17., 1.), vec4(11.2, 18.4, 15.5, -3.), vec4(14.6, 23., 19.5, 1.), vec4(12.7, 31., 14.5, -4.), vec4(19.5, 36., 22., 2.), vec4(7.2, 13.4, 2.9, -1.), vec4(8.4, 15.2, 5.0, 4.),
  vec4(-24., 44., 22., 3.), vec4(17.2, 49., 16., -1.));

float bank(vec2 p) {
  float side = abs(p.x + .4 * sin(p.y * .2));
  float edge = 10.0 + 2.2 * sin(p.x * .31 + .7) + 2.5 * (noise(p * .21) - .5) + min(.62 * pow(max(side - 3.3, 0.), 2.), 32.);
  float in_ = 1. - smoothstep(-5., 0., (p.y - edge) / (1. + .16 * max(side - 4., 0.)));
  float h = in_ * (.42 + .055 * side + .25 * fbm(p * .22, 3)) + .10 * fbm(p * 1.1, 3) * in_;
  return h - .22 + .018 * in_ * fbm(p * 7., 3);
}

// The trees are pictures (iTex1: four spruces side by side, needles and snow drawn one by one),
// standing upright and facing the viewer. Color is stored as sqrt(radiance / 4).
vec3 glow(vec3 c) {  // the painted trees, in the light of this morning
  float v = dot(c, vec3(.3, .5, .2));
  return c * mix(vec3(.74, .88, 1.16), vec3(1.30, .96, .74), smoothstep(.45, 1.9, v));
}
bool spruce(vec2 uv, float kind, out vec3 col) {
  if (abs(uv.x) > .2187 || uv.y < 0. || uv.y > 1.) return false;
  vec4 c = texture(iTex1, vec2((uv.x / .4375 + .5 + kind) / 4., uv.y));
  if (c.a < rnd()) return false;
  c.rgb /= max(c.a, .01); col = c.rgb * c.rgb * 4.;
  return true;
}
float marchNear(vec3 o, vec3 d, float tmax, out int mat, out vec3 col) {
  mat = -1; float t = .01, hit = -1.;
  for (int i = 0; i < 150; i++) {
    vec3 p = o + d * t; float h = (p.z - bank(p.xy)) * .7;
    if (h < .0010 * t + .0015) { hit = t; mat = SNOW; break; }
    t += h;
    if (t > tmax || (p.z > 3.4 && d.z > 0.) || p.y > 62. || p.y < -30. || abs(p.x) > 60.) break;
  }
  for (int i = 0; i < N_TREES; i++) {
    vec4 T = TREES[i]; float tt = (T.y - o.y) / d.y;
    if (tt < .02 || tt > tmax || (hit > 0. && tt > hit)) continue;
    vec3 p = o + d * tt; if (abs(p.x - T.x) > .22 * T.z) continue;
    // The boughs near the ground follow the slope a little, the crown above stands upright.
    float root = bank(T.xy), up = clamp((p.z - root) / T.z, 0., 1.);
    float ground = root + clamp(bank(vec2(p.x, T.y)) - root, -.022 * T.z, .05 * T.z) * smoothstep(.16, .0, up);
    vec2 uv = vec2(p.x - T.x, p.z - ground + .012 * T.z) / T.z; vec3 c;
    if (T.w < 0.) uv.x = -uv.x;
    if (spruce(uv, mod(abs(T.w), 4.), c)) { hit = tt; mat = TREE; col = c; }
  }
  return hit;
}
float marchNear(vec3 o, vec3 d, float tmax, out int mat) { vec3 c; return marchNear(o, d, tmax, mat, c); }
vec3 nearNormal(vec3 p, float e) {
  vec2 k = vec2(e, 0);
  return normalize(vec3(bank(p.xy - k) - bank(p.xy + k), bank(p.xy - k.yx) - bank(p.xy + k.yx), 2. * e));
}

// ---- the forest on the far shore: rows of flat spruces, each row a little farther away
bool forest(vec3 o, vec3 d, float t0, float t1, out float t, out vec3 col) {
  for (int k = 0; k < 9; k++) {
    float y = 300. + 24. * float(k) + 2. * float(k * k); t = (y - o.y) / d.y;
    if (d.y <= 0. || t < t0) continue;
    if (t1 > 0. && t > t1) return false;
    vec3 p = o + d * t; float ground = -1. + 1.4 * float(k);
    if (p.z > ground + 30.) continue;
    float cell = 5.2, i0 = floor(p.x / cell);
    for (int j = -1; j <= 1; j++) {
      float i = i0 + float(j), h = hash21(vec2(i, k)), h2 = hash21(vec2(i, k + 40));
      if (h2 > .45 + fbm(vec2(i * .16, float(k) * .7), 2)) continue;
      float H = mix(9., 28., h * sqrt(h));
      vec2 uv = vec2(p.x - (i + .5 + .7 * (h2 - .5)) * cell, p.z - ground) / H;
      if (spruce(uv, floor(h * 97.) - 4. * floor(h * 24.25), col)) return true;
    }
  }
  return false;
}
vec3 haze(vec3 c, float t, vec3 d) {
  vec3 air = mix(vec3(1.02, 1.08, 1.36), vec3(1.85, 1.28, .95), pow(max(dot(normalize(vec3(d.xy, 0)), normalize(vec3(SUN.xy, 0))), 0.), 3.) * .8);
  return mix(c, air, 1. - exp(-t * .00021));
}

vec3 hillColor(vec3 p, float t, vec3 d) {
  float e = .0016 * t + .3;
  vec2 k = vec2(e, 0);
  vec3 n = normalize(vec3(hills(p.xy - k, 10) - hills(p.xy + k, 10), hills(p.xy - k.yx, 10) - hills(p.xy + k.yx, 10), 2. * e));
  float lit = marchHills(p + n * 3. + vec3(0, 0, 2), normalize(SUN + vec3(0, 0, .17)), 6., 2400., 6) < 0. ? 1. : 0.;  // a little higher, or only the summits would see it
  float rough = fbm(p.xy * .035, 4);
  float rock = smoothstep(.64, .47, n.z + .20 * (rough - .5));
  vec3 al = mix(vec3(.90, .93, .97), mix(vec3(.17, .19, .23), vec3(.33, .33, .35), fbm(p * .05, 3)), rock);
  // Forest up to the tree line.
  float wood = smoothstep(230., 90., p.z + 130. * (fbm(p.xy * .006, 4) - .5)) * smoothstep(.30, .62, n.z);
  float tips = noise(p.xy * vec2(.32, .12)) * .6 + .4 * noise(p.xy * .55);
  al = mix(al, mix(vec3(.09, .15, .17), vec3(.62, .70, .76), smoothstep(.50, .72, tips)), wood * .88);
  vec3 c = al * (SUN_COLOR * vec3(1.30, .96, .80) * max(dot(n, SUN), 0.) * lit + vec3(.50, .70, 1.0) * (.62 + .45 * n.z) + vec3(.16, .14, .12) * max(-dot(n.xy, SUN.xy), 0.));
  return haze(c, t, d);
}

// Everything beyond the near trees: mountains, forest, sky.
vec3 beyond(vec3 o, vec3 d) {
  float tl = d.z < 0. ? -o.z / d.z : -1.;
  float th = marchHills(o, d, 150., 6500., 8);
  float tf; vec3 fc;
  if (forest(o, d, 60., th, tf, fc)) {
    // Mist lies on the ice before the far shore and drifts up between the trees.
    vec3 p = o + d * tf; float low = exp(-max(p.z + 5. * (fbm(vec2(p.x * .012, p.z * .05), 3) - .5), 0.) * .10);
    return mix(haze(glow(fc), tf * 2.2, d), vec3(1.90, 1.52, 1.34), .72 * low);
  }
  if (th > 0.) return hillColor(o + d * th, th, d);
  return sky(d);
}

vec3 iceColor(vec2 p, out float drift, out float crack) {
  float w = fbm(p * .16, 5);
  drift = smoothstep(.50, .60, fbm(p * vec2(.045, .10) + 7. + w * .5, 6) + .05 * fbm(p * 1.4, 4));
  crack = 0.;
  for (int k = 0; k < 3; k++) {
    float f = k == 0 ? .055 : k == 1 ? .15 : .42;
    vec2 q = p * f + (vec2(fbm(p * f * 1.6, 4), fbm(p * f * 1.6 + 31., 4)) - .5) * 1.4 + float(k) * 9.;
    vec2 c = cells(q); float e = c.y - c.x;
    crack = max(crack, (k == 0 ? 1. : k == 1 ? .7 : .4) * (smoothstep(.030, .0, e) + .30 * exp(-e * 11.) * noise(p * 3.)));
  }
  vec3 deep = mix(vec3(.045, .20, .29), vec3(.13, .39, .48), w);
  return mix(deep, vec3(.80, .91, .95), clamp(crack, 0., 1.) * .85);
}

vec4 render(vec2 px) {
  vec2 uv = (px - iResolution * vec2(.5, .425)) / iResolution.x;
  vec3 o = vec3(0, 0, EYE), d = normalize(vec3(uv.x * 1.22, 1., uv.y * 1.22)), sum = vec3(0), thr = vec3(1);
  for (int b = 0; b < 4; b++) {
    int mat; vec3 painted; float t = marchNear(o, d, 90., mat, painted);
    float tl = d.z < 0. ? (0. - o.z) / d.z : -1.;
    if (tl > 0. && (t < 0. || tl < t) && (o + d * tl).y < 292.) {
      vec3 p = o + d * tl; float drift, crack; vec3 al = iceColor(p.xy, drift, crack);
      float far = clamp(tl / 160., 0., 1.);
      if (rnd() < drift) {
        vec2 g = p.xy * 3.; vec3 n = normalize(vec3((fbm(g + .3, 3) - fbm(g, 3)) * .9, (fbm(g + vec2(0, .3), 3) - fbm(g, 3)) * .9, 1));
        al = vec3(.92, .94, .97);
        int m; if (marchNear(p + vec3(0, 0, .02), coneDir(SUN, .02), 90., m) < 0.) sum += haze(thr * al * SUN_COLOR * max(dot(n, SUN), 0.), 0., d);
        thr *= al; o = p + vec3(0, 0, .02); d = cosineDir(n); continue;
      }
      float ripple = (.012 + .05 * crack);
      vec3 n = normalize(vec3((fbm(p.xy * vec2(1.1, .5), 3) - .5) * ripple + (rnd() - .5) * .035, (fbm(p.xy * vec2(1.1, .5) + 9., 3) - .5) * ripple + (rnd() - .5) * .05, 1));
      float f = .03 + .97 * pow(1. - max(dot(-d, n), 0.), 4.2);
      if (rnd() < f) { o = p + vec3(0, 0, .02); d = reflect(d, n); d.z = abs(d.z); thr *= mix(vec3(.80, .92, .98), vec3(1), .5); continue; }
      int m; float open = marchNear(p + vec3(0, 0, .02), coneDir(SUN, .02), 90., m) < 0. ? 1. : 0.;
      sum += thr * al * (SUN_COLOR * SUN.z * open * 1.1 + vec3(.55, .74, .96) * .9);
      break;
    }
    if (t < 0.) { sum += thr * (b < 2 ? beyond(o, d) : sky(d)); break; }
    if (mat == TREE) { sum += thr * glow(painted); break; }
    vec3 p = o + d * t, n = nearNormal(p, max(.006, .0012 * t));
    vec2 g = p.xy * 5.; n = normalize(n + vec3(fbm(g + .4, 3) - fbm(g, 3), fbm(g + vec2(0, .4), 3) - fbm(g, 3), 0) * .5);
    vec3 al = vec3(.94, .955, .975);
    if (b == 0 && hash21(floor(p.xy * 90.)) > .9965) sum += thr * vec3(1.6);
    vec3 q = p + n * (.01 + .0008 * t); int m;
    vec3 l = coneDir(SUN, .02); float nl = dot(n, l) * .85 + .15;  // light spreads inside the snow
    if (nl > 0. && marchNear(q, l, 70., m) < 0.) sum += thr * al * SUN_COLOR * nl;
    if (b == 2) { sum += thr * al * vec3(.55, .70, .92) * .5; break; }
    thr *= al; o = q; d = cosineDir(n);
  }
  return vec4(min(sum, vec3(12)), 1);
}
#endif

#if SCENE == 3 || SCENE == 4
// ---- the board: squares of wind-packed snow on black lake ice. One unit is a square.
float checker(vec2 p, out float edge) {
  vec2 w = p + (vec2(texture(iTex0, p * .19).r, texture(iTex0, p * .19 + .5).r) - .5) * .085 + (vec2(texture(iTex0, p * .55).g, texture(iTex0, p * .55 + .5).g) - .5) * .045;
  vec2 i = floor(w), f = abs(fract(w) - .5);
  edge = .5 - max(f.x, f.y);
  return mod(i.x + i.y, 2.);  // 1: snow (a light square)
}
float snowTop(vec2 p) {
  float e, s = checker(p, e);
  float h = s * smoothstep(0., .13, e) * (.085 + .055 * (texture(iTex0, p * .30).r - .5) + .026 * (texture(iTex0, p * .8).g - .5) + .006 * (texture(iTex0, p * 2.1).b - .5));
  return h - .012 * (1. - s) - .002;
}
vec3 iceLook(vec2 p, vec2 shift) {
  // Seen through the ice: dark water, cracks as white sheets that lean away, strings of bubbles.
  vec3 c = mix(vec3(.075, .27, .36), vec3(.24, .52, .60), smoothstep(.25, .75, texture(iTex0, (p + shift) * .055).r));
  c = mix(c, vec3(.36, .62, .68), .5 * smoothstep(.5, .8, texture(iTex0, (p + shift * .6) * .13).g));
  for (int k = 0; k < 3; k++) {
    float f = k == 0 ? .42 : k == 1 ? 1.05 : 2.4;
    float best = 0.;
    for (int z = 0; z < 10; z++) {
      vec2 q = p + shift * float(z) * .020 * (k == 0 ? 2. : 1.);
      q = q * f + (vec2(texture(iTex0, q * .06 * f).r, texture(iTex0, q * .06 * f + .37).r) - .5) * 1.5 + float(k) * 13.;
      vec2 c2 = cells(q); float e = (c2.y - c2.x) / f;
      best = max(best, (z == 0 ? 1. : .42 * (1. - float(z) * .1)) * (smoothstep(z == 0 ? .015 : .026, .0, e) + .08 * exp(-e * 16.)));
    }
    c = mix(c, vec3(.88, .96, .98), clamp(best, 0., 1.) * (k == 0 ? .72 : k == 1 ? .46 : .22) * smoothstep(.30, .62, texture(iTex0, p * .08 + float(k) * .3).r + .12));
  }
  for (int z = 0; z < 4; z++) {
    vec2 q = (p + shift * (.12 + .16 * float(z))) * 7.5, i = floor(q);
    float on = hash21(i + 3.); if (on < .90 || texture(iTex0, i * .011).g < .50) continue;
    vec2 o = i + .5 + .35 * (hash22(i) - .5); float r = .12 + .26 * hash21(i + 8.);
    float d = length(q - o) - r * (1. - .12 * float(z));
    c = mix(c, vec3(.86, .95, .97), (.60 - .12 * float(z)) * (.35 * smoothstep(.03, -.03, d) + .65 * smoothstep(.05, .0, abs(d))));
  }
  return c;
}
float marchSnow(vec3 o, vec3 d) {
  float t = 0.;
  for (int i = 0; i < 90; i++) {
    vec3 p = o + d * t; if (p.z > .16 && d.z > 0.) return -1.;
    float h = p.z - snowTop(p.xy); if (h < .0006 && p.z > .0) return t;
    if (p.z <= 0.) return d.z < 0. ? t : -1.;
    t += max(h * .55, .0010);
  }
  return -1.;
}
vec4 render(vec2 px) {
  vec2 xy = px / iResolution.x * 8.;
  vec3 o = vec3(xy, .2), d = vec3(0, 0, -1), sum = vec3(0), thr = vec3(1);
  vec3 sun = normalize(vec3(-.62, .52, .56));
  for (int b = 0; b < 4; b++) {
    float t = marchSnow(o, d);
    if (t < 0.) { sum += thr * mix(vec3(.86, .92, .98), vec3(.52, .72, .95), clamp(d.z, 0., 1.)) * 1.05; break; }
    vec3 p = o + d * t; vec3 l = coneDir(sun, .03);
    if (p.z <= .0008) {
      vec3 al = iceLook(p.xy, vec2(.9, -.9));
      float open = marchSnow(vec3(p.xy, .002), l) < 0. ? 1. : 0.;
      if (rnd() < .05) { d = vec3(0, 0, 1); o = vec3(p.xy, .002); continue; }
      sum += thr * al * vec3(1., .93, .82) * 2.2 * l.z * open;
      thr *= al; o = vec3(p.xy, .002); d = cosineDir(vec3(0, 0, 1)); continue;
    }
    vec2 e = vec2(.006, 0);
    vec3 n = normalize(vec3(snowTop(p.xy - e) - snowTop(p.xy + e), snowTop(p.xy - e.yx) - snowTop(p.xy + e.yx), 2. * e.x));
    n = normalize(n + vec3(vec2(texture(iTex0, p.xy * 1.7).a, texture(iTex0, p.yx * 1.7 + .3).a) - .5, 0) * .16);
    vec3 al = vec3(.95, .965, .98); vec3 q = p + n * .003;
    float nl = dot(n, l) * .86 + .14;
    if (nl > 0. && marchSnow(q, l) < 0.) sum += thr * al * vec3(1., .93, .82) * 2.2 * nl;
    if (b == 0 && hash21(floor(p.xy * 150.)) > .9975) sum += vec3(.8);
    thr *= al; o = q; d = cosineDir(n);
  }
  return vec4(sum, 1);
}
#endif
