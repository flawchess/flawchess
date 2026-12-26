// The 3D rook of the homepage, free-standing on a transparent ground: scripts/logo/render_rook.py.
// breakAt() and cracks() are generated there.
vec2 solid(vec3 p) {
  float b = sdRod(vec2(length(p.xy), p.z - .33), .28, .38, .0); if (b > .15) return vec2(b, 1.);
  vec2 v[14] = vec2[14](vec2(0, 0), vec2(.250, 0), vec2(.256, .055), vec2(.212, .092), vec2(.216, .122), vec2(.168, .165), vec2(.142, .28), vec2(.132, .385), vec2(.172, .415), vec2(.172, .438), vec2(.158, .452), vec2(.204, .505), vec2(.204, .665), vec2(0, .665));
  float d = turned(p, v, 14) - .008, r = length(p.xy), a = mod(atan(p.y, p.x) + PI / 6., PI / 3.) - PI / 6.;
  d = smax(d, -sdRod(vec2(r, p.z - .68), .140, .100, .01), .008);
  d = smax(d, -sdBox(vec3(r * cos(a) - .19, r * sin(a), p.z - .68), vec3(.09, .030, .078), .004), .007) * .9;
  vec2 s = shake(p.xz); return vec2(d, p.z > .470 && s.x > breakAt(s.y) ? 2. : 1.);
}
vec3 timber(vec3 q, float v) { return mix(hex(0xd8cdb8), hex(0xf6f1e6), v); }
const float WOOD = 1., METAL = 2.;
vec2 map(vec3 p) { return solid(p); }
float march(vec3 o, vec3 d, float far, out float m) {
  float t = 0.; m = -1.;
  for (int i = 0; i < 260; i++) {
    vec3 p = o + d * t;
    if (t > far || p.y > 3. || p.y < -9. || abs(p.x) > 6. || abs(p.z) > 6.) return -1.;
    vec2 r = map(p);
    if (r.x < .0002 + .00004 * t) { m = r.y; return t; }
    t += r.x;
  }
  return -1.;
}
vec3 normalAt(vec3 p) {
  vec3 n = vec3(0);
  for (int i = min(0, iSample); i < 4; i++) { vec3 e = .5773 * (2. * vec3(((i + 3) >> 1) & 1, (i >> 1) & 1, i & 1) - 1.); n += e * map(p + .0008 * e).x; }
  return normalize(n);
}
vec2 shake(vec2 p) { return p + .022 * (vec2(noise(p * 26. + 3.), noise(p * 26. + 51.)) - .5) + .0045 * (vec2(noise(p * 90. + 9.), noise(p * 90. + 71.)) - .5); }
float crackLine(vec2 p, vec3 a, vec3 b) { vec2 e = b.xy - a.xy, q = p - a.xy; float s = clamp(dot(q, e) / dot(e, e), 0., 1.); return length(q - e * s) / mix(a.z, b.z, s); }
float seam(vec3 q) { return cracks(shake(vec2(q.x, q.z))); }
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
    float m; float t = march(o, d, 20., m);
    if (t < 0.) { if (b == 0) return vec4(0); sum += thr * room(d); break; }
    vec3 p = o + d * t, n = normalAt(p), q = p, al; float gloss = .06, blur = .03; bool metal = false;
    if (m == METAL) { metal = rnd() < .62; al = metal ? vec3(1., .52, .13) : vec3(.74, .27, .022); blur = .28; gloss = .10; }
    else al = timber(q, fbm(q * vec3(20., 20., 5.), 3));
    {
      float wide = SEAM_W * (.80 + .45 * noise(q * 22.)), s = seam(q);
      if (s < wide * 1.7) {
        vec3 slope; for (int k = min(0, iSample); k < 3; k++) slope[k] = (seam(p + .0010 * vec3(k == 0, k == 1, k == 2)) - s) / .0010;
        slope -= n * dot(slope, n);
        s /= clamp(length(slope), .15, 1.2);
        if (s < wide) { metal = true; al = vec3(1., .72, .32); blur = .24; n = normalize(n - slope * .8 * smoothstep(0., wide, s) + .08 * (hash33(floor(q * 260.)) - .5)); }
        else al *= mix(.30, 1., smoothstep(wide, wide * 1.7, s));
      }
    }
    vec3 r = p + n * .002;
    if (metal ? rnd() < .82 : rnd() < gloss + .85 * pow(1. - clamp(dot(-d, n), 0., 1.), 5.)) {
      if (metal) thr *= al;
      o = r; d = normalize(reflect(d, n) + blur * cosineDir(n)); if (dot(d, n) < 0.) d = reflect(d, n); continue;
    }
    thr *= al;
    vec3 L = vec3(-3.6, -4.2, 4.4) + (vec3(rnd(), rnd(), rnd()) - .5) * 1.7 - r; float reach = length(L), m2; L /= reach;
    if (dot(n, L) > 0. && march(r, L, reach, m2) < 0.) sum += thr * vec3(1., .86, .68) * KEY_POWER * dot(n, L) / (reach * reach);
    o = r; d = cosineDir(n);
  }
  return vec4(min(sum, vec3(3.)), 1);
}
