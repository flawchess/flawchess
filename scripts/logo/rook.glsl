// The mended rook in 3D: base at z = 0, .74 high, foot radius .264. Shared by every scene, needs common.glsl and staunton.glsl.
#define SEAM_W .0105
vec2 shake(vec2 p) { return p + .022 * (vec2(noise(p * 26. + 3.), noise(p * 26. + 51.)) - .5) + .0045 * (vec2(noise(p * 90. + 9.), noise(p * 90. + 71.)) - .5); }
float crackLine(vec2 p, vec3 a, vec3 b) { vec2 e = b.xy - a.xy, q = p - a.xy; float s = clamp(dot(q, e) / dot(e, e), 0., 1.); return length(q - e * s) / mix(a.z, b.z, s); }
float breakAt(float z) {
  if (z > .600) return mix(.012, -.016, clamp((.72 - z) / .12, 0., 1.));
  if (z > .535) return mix(-.016, .030, clamp((.600 - z) / .065, 0., 1.));
  if (z > .470) return mix(.030, .010, clamp((.535 - z) / .065, 0., 1.));
  return .010;
}
float cracks(vec2 q) {
  float d = 9.;
  d = min(d, crackLine(q, vec3(.012, .72, 1.15), vec3(-.016, .600, 1.15))); d = min(d, crackLine(q, vec3(-.016, .600, 1.15), vec3(.030, .535, 1.15)));
  d = min(d, crackLine(q, vec3(.030, .535, 1.15), vec3(.010, .47, 1.15))); d = min(d, crackLine(q, vec3(.010, .47, 1.1), vec3(.022, .405, 1.05)));
  d = min(d, crackLine(q, vec3(.022, .405, 1.05), vec3(.050, .330, 1.))); d = min(d, crackLine(q, vec3(.050, .330, 1.), vec3(-.018, .250, 1.)));
  d = min(d, crackLine(q, vec3(-.018, .250, 1.), vec3(.036, .165, 1.))); d = min(d, crackLine(q, vec3(.036, .165, 1.), vec3(.006, .100, 1.)));
  d = min(d, crackLine(q, vec3(.006, .100, 1.), vec3(.030, .045, .95))); d = min(d, crackLine(q, vec3(.030, .045, .95), vec3(.012, -.03, .95)));
  d = min(d, crackLine(q, vec3(-.018, .250, .75), vec3(-.070, .225, .55))); d = min(d, crackLine(q, vec3(-.070, .225, .55), vec3(-.095, .175, .1)));
  d = min(d, crackLine(q, vec3(.050, .330, .6), vec3(.092, .315, .1)));
  d = min(d, crackLine(q, vec3(.036, .165, .7), vec3(.110, .120, .6))); d = min(d, crackLine(q, vec3(.110, .120, .6), vec3(.170, .070, .5))); d = min(d, crackLine(q, vec3(.170, .070, .5), vec3(.215, .060, .1)));
  return d;
}
float logoRook(vec3 p) {
  float b = sdRod(vec2(length(p.xy), p.z - .33), .28, .38, .0); if (b > .15) return b;
  vec2 v[14] = vec2[14](vec2(0, 0), vec2(.250, 0), vec2(.256, .055), vec2(.212, .092), vec2(.216, .122), vec2(.168, .165), vec2(.142, .28), vec2(.132, .385), vec2(.172, .415), vec2(.172, .438), vec2(.158, .452), vec2(.204, .505), vec2(.204, .665), vec2(0, .665));
  float d = turned(p, v, 14) - .008, r = length(p.xy), a = mod(atan(p.y, p.x) + PI / 6., PI / 3.) - PI / 6.;
  d = smax(d, -sdRod(vec2(r, p.z - .68), .140, .100, .01), .008);
  return smax(d, -sdBox(vec3(r * cos(a) - .19, r * sin(a), p.z - .68), vec3(.09, .030, .078), .004), .007) * .9;
}
bool shard(vec3 p) { vec2 s = shake(p.xz); return p.z > .470 && s.x > breakAt(s.y); }
float rookSeam(vec3 q) { return cracks(shake(q.xz)); }
// Ivory, the gold shard and the gold seam. In: point in the rook's own space, its normal there. Out: color, normal, blur; returns true for metal.
bool rookSkin(vec3 q, inout vec3 n, out vec3 al, out float blur, out float gloss) {
  bool metal = false; gloss = .06; blur = .03;
  if (shard(q)) { metal = rnd() < .62; al = metal ? vec3(1., .52, .13) : vec3(.74, .27, .022); blur = .28; gloss = .10; }
  else al = mix(hex(0xd8cdb8), hex(0xf6f1e6), fbm(q * vec3(20., 20., 5.), 3));
  float wide = SEAM_W * (.80 + .45 * noise(q * 22.)), s = rookSeam(q);
  if (s < wide * 1.7) {
    vec3 slope; for (int k = min(0, iSample); k < 3; k++) slope[k] = (rookSeam(q + .0010 * vec3(k == 0, k == 1, k == 2)) - s) / .0010;
    slope -= n * dot(slope, n);
    s /= clamp(length(slope), .15, 1.2);
    if (s < wide) { metal = true; al = vec3(1., .72, .32); blur = .24; n = normalize(n - slope * .8 * smoothstep(0., wide, s) + .08 * (hash33(floor(q * 260.)) - .5)); }
    else al *= mix(.30, 1., smoothstep(wide, wide * 1.7, s));
  }
  return metal;
}
