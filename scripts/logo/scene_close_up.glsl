// The link preview: the mended rook on a dark, polished floor, so close that only its crown is in the picture.
const float FLOOR = 0., LOGO = 1.;
vec2 map(vec3 p) {
  vec2 r = vec2(p.z, FLOOR);
  vec3 h = p; h.xy *= rot(HERO_TURN); float d = logoRook(h); if (d < r.x) r = vec2(d, LOGO);
  return r;
}
float march(vec3 o, vec3 d, float far, out float m) {
  float t = 0.; m = -1.;
  for (int i = 0; i < 260; i++) {
    vec3 p = o + d * t; if (t > far || p.z > 6.) return -1.;
    vec2 r = map(p); if (r.x < .0002 + .00005 * t) { m = r.y; return t; }
    t += r.x;
  }
  return -1.;
}
vec3 normalAt(vec3 p) { vec3 n = vec3(0); for (int i = min(0, iSample); i < 4; i++) { vec3 e = .5773 * (2. * vec3(((i + 3) >> 1) & 1, (i >> 1) & 1, i & 1) - 1.); n += e * map(p + .0008 * e).x; } return normalize(n); }
vec3 room(vec3 d) {
  vec3 c = vec3(.20, .125, .07) * AMBIENT * (.45 + .55 * max(d.z, 0.)) + vec3(.42, .26, .13) * AMBIENT * smoothstep(.2, -.9, d.y) * smoothstep(-.5, .6, d.z);
  c += vec3(3.4, 2.05, 1.0) * smoothstep(.80, .97, dot(d, normalize(vec3(-.75, -.55, .75))));
  c += vec3(3.0, 1.75, .85) * smoothstep(.10, .06, abs(d.y - .30)) * smoothstep(.55, .75, d.x) * smoothstep(-.45, -.2, d.z) * smoothstep(.75, .55, d.z);
  c += vec3(1.3, .95, .65) * smoothstep(.09, .05, abs(d.y - .12)) * smoothstep(-.6, -.8, d.x) * smoothstep(-.3, 0., d.z);
  return c;
}
vec3 backdrop(vec3 d, vec2 uv) { float g = exp(-dot((uv - GLOW_AT) * vec2(.9, 1.5), (uv - GLOW_AT) * vec2(.9, 1.5)) * 5.); return mix(vec3(.0052, .0038, .0030), GLOW, g); }
vec4 render(vec2 px) {
  vec2 uv = (px - .5 * iResolution) / iResolution.y;
  vec3 at = CAM_AT, o = at + CAM_FROM; vec3 f = normalize(at - o), rgt = normalize(cross(f, vec3(0, 0, 1))), up = cross(rgt, f);
  float len = length(CAM_FROM); vec3 d = normalize(f * len + (rgt * (uv.x + SHIFT.x) + up * (uv.y + SHIFT.y)) * SPAN);
  float a = 2. * PI * rnd(), lens = LENS * sqrt(rnd()); vec3 focus = o + d * FOCUS; o += (rgt * cos(a) + up * sin(a)) * lens; d = normalize(focus - o);
  vec3 sum = vec3(0), thr = vec3(1);
  for (int b = 0; b < 6; b++) {
    float m; float t = march(o, d, 30., m);
    vec3 p = o + d * t; bool lost = t < 0. || (m == FLOOR && p.y > 3.2);
    if (lost) { sum += thr * (b == 0 ? backdrop(d, uv) : room(d)); break; }
    vec3 n = normalAt(p), al; float gloss = .06, blur = .03; bool metal = false;
    if (m == LOGO) { vec3 q = p; q.xy *= rot(HERO_TURN); vec3 k = n; k.xy *= rot(HERO_TURN); metal = rookSkin(q, k, al, blur, gloss); n = k; n.xy *= rot(-HERO_TURN); }
    else { n = vec3(0, 0, 1); al = FLOOR_COLOR; gloss = FLOOR_GLOSS; blur = .035 + .05 * noise(p.xy * 3.);
      if (b == 0) { float fade = smoothstep(.7, 3.2, p.y); if (rnd() < fade) { sum += thr * backdrop(d, uv); break; } } }
    vec3 r = p + n * .002;
    if (metal ? rnd() < .82 : rnd() < gloss + .85 * pow(1. - clamp(dot(-d, n), 0., 1.), 5.)) {
      if (metal) thr *= al;
      o = r; d = normalize(reflect(d, n) + blur * cosineDir(n)); if (dot(d, n) < 0.) d = reflect(d, n); continue;
    }
    thr *= al;
    vec3 L = KEY_AT + (vec3(rnd(), rnd(), rnd()) - .5) * KEY_SOFT - r; float reach = length(L), m2; L /= reach;
    if (dot(n, L) > 0. && march(r, L, reach, m2) < 0.) sum += thr * vec3(1., .86, .68) * KEY_POWER * dot(n, L) / (reach * reach);
    o = r; d = cosineDir(n);
  }
  return vec4(min(sum, vec3(3.)), 1);
}
