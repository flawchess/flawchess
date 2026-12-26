// The homepage's rook, free-standing on a transparent ground.
float map(vec3 p) { return logoRook(p); }
float march(vec3 o, vec3 d, float far) {
  float t = 0.;
  for (int i = 0; i < 260; i++) {
    vec3 p = o + d * t;
    if (t > far || p.y > 3. || p.y < -9. || abs(p.x) > 6. || abs(p.z) > 6.) return -1.;
    float r = map(p);
    if (r < .0002 + .00004 * t) return t;
    t += r;
  }
  return -1.;
}
vec3 normalAt(vec3 p) {
  vec3 n = vec3(0);
  for (int i = min(0, iSample); i < 4; i++) { vec3 e = .5773 * (2. * vec3(((i + 3) >> 1) & 1, (i >> 1) & 1, i & 1) - 1.); n += e * map(p + .0008 * e); }
  return normalize(n);
}
vec3 room(vec3 d) {
  vec3 c = vec3(.20, .125, .07) * (.45 + .55 * max(d.z, 0.)) + vec3(.42, .26, .13) * smoothstep(.2, -.9, d.y) * smoothstep(-.5, .6, d.z);
  c += vec3(3.4, 2.05, 1.0) * smoothstep(.80, .97, dot(d, normalize(vec3(-.75, -.55, .75))));
  c += vec3(3.0, 1.75, .85) * smoothstep(.10, .06, abs(d.y - .30)) * smoothstep(.55, .75, d.x) * smoothstep(-.45, -.2, d.z) * smoothstep(.75, .55, d.z);
  c += vec3(1.5, .72, .30) * smoothstep(.90, .97, dot(d, normalize(vec3(.35, -.7, -.25))));
  c += vec3(1.3, .95, .65) * smoothstep(.09, .05, abs(d.y - .12)) * smoothstep(-.6, -.8, d.x) * smoothstep(-.3, 0., d.z);
  return c;
}
vec4 render(vec2 px) {
  vec2 uv = (px - .5 * iResolution) / iResolution.y;
  vec3 at = CAM_AT, o = at + vec3(0., -5.2, CAM_Z);
  vec3 f = normalize(at - o), rgt = normalize(cross(f, vec3(0, 0, 1))), up = cross(rgt, f);
  vec3 d = normalize(f * 5.2 + (rgt * uv.x + up * uv.y) * SPAN);
  vec3 sum = vec3(0), thr = vec3(1);
  for (int b = 0; b < 6; b++) {
    float t = march(o, d, 20.);
    if (t < 0.) { if (b == 0) return vec4(0); sum += thr * room(d); break; }
    vec3 p = o + d * t, n = normalAt(p), al; float gloss, blur;
    bool metal = rookSkin(p, n, al, blur, gloss);
    vec3 r = p + n * .002;
    if (metal ? rnd() < .82 : rnd() < gloss + .85 * pow(1. - clamp(dot(-d, n), 0., 1.), 5.)) {
      if (metal) thr *= al;
      o = r; d = normalize(reflect(d, n) + blur * cosineDir(n)); if (dot(d, n) < 0.) d = reflect(d, n); continue;
    }
    thr *= al;
    vec3 L = vec3(-3.6, -4.2, 4.4) + (vec3(rnd(), rnd(), rnd()) - .5) * 1.7 - r; float reach = length(L); L /= reach;
    if (dot(n, L) > 0. && march(r, L, reach) < 0.) sum += thr * vec3(1., .86, .68) * KEY_POWER * dot(n, L) / (reach * reach);
    o = r; d = cosineDir(n);
  }
  return vec4(min(sum, vec3(3.)), 1);
}
