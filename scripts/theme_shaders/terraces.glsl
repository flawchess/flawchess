// A backup for the Classic theme's page, not in use: the board as a landscape. Every square is a wooden
// block of its own height; on both sides they climb out of a valley, and it goes on to the horizon. The
// sun is about to set on the left, a white king looks out from one side and a black knight from the other.
#include "common.glsl"
#include "staunton.glsl"
const float BLOCK = 0., WHITE = 1., BLACK = 2.;
// The light comes in a little higher than the disk stands, or the ridges would shade everything.
const vec3 DISK = normalize(vec3(-.405, 1., .088)), SUN = normalize(vec3(-.62, 1., .215)), SUN_COLOR = vec3(1., .47, .23) * 4.6;
const float HIGHEST = 7.5, PIECE = 2.0;
const vec2 KING_CELL = vec2(-5, 1), KNIGHT_CELL = vec2(4, 1);

float level(vec2 c) {
  vec2 p = c + .5; float x = abs(p.x);
  float side = smoothstep(1.6, 9.5, x), h = 3.6 * side + 1.5 * smoothstep(7., 26., x);
  h += (noise(c * .27 + 3.) - .42) * 4.2 * smoothstep(1., 6., x) + (noise(c * .11 + 50.) - .5) * 3.4 * smoothstep(9., 30., p.y) * smoothstep(1., 9., x);
  h *= smoothstep(-7.5, 1.5, p.y) * .85 + .15;
  // Low toward the sun, or the ridge hides it.
  h *= mix(1., .40, smoothstep(6., 22., p.y) * smoothstep(.22, .06, abs(p.x / (p.y + 9.) + .40)));
  // A gap for the light that falls on the king.
  if (p.y > 1. && abs(p.x + 4.5 + .62 * (p.y - 1.5)) < 1.9) h = min(h, 1.1 + .13 * (p.y - 1.));
  h = floor(max(h, 0.) * 2.2) / 2.2 + .10 * hash21(c + 11.);
  if (c == KING_CELL) return 1.15; if (c == KNIGHT_CELL) return 1.05;
  // Nothing stands in front of the two.
  if (c.y < 1. && c.y > -9.) h = min(h, .95 - .12 * (1. - c.y) + .08 * hash21(c));
  return max(h, 0.);
}
// 0 none, else 1 + the kind of piece; the sign says the color.
float standing(vec2 c) {
  if (c == KING_CELL) return 1.; if (c == KNIGHT_CELL) return -2.;
  if (c.y < 2. || c.y > 46.) return 0.;
  float h = hash21(c * 1.7 + 71.); if (h > .060) return 0.;
  float kind = floor(h / .060 * 6.) + 1.; kind = kind < 2. ? 3. : kind;
  return c.x < 0. ? kind : -kind;
}
float piece(vec3 p, float kind) {
  float k = abs(kind); p /= PIECE;
  if (kind < 0. && k == 2.) p.xy *= rot(2.65); else if (k == 2.) p.xy *= rot(.5);
  return PIECE * (k == 1. ? king(p) : k == 2. ? knight(p) : k == 3. ? pawn(p) : k == 4. ? rook(p) : k == 5. ? bishop(p) : queen(p));
}
struct Hit { float t; vec3 n; float m; vec2 c; float h; };
bool march(vec3 o, vec3 d, float far, out Hit hit) {
  vec2 c = floor(o.xy), s = vec2(d.x < 0. ? -1. : 1., d.y < 0. ? -1. : 1.), inv = 1. / max(abs(d.xy), 1e-6);
  vec2 next = (s * (c - o.xy) + .5 + .5 * s) * inv; float t = 0.; vec3 side = vec3(0, 0, 1);
  for (int i = 0; i < 190; i++) {
    float leave = min(next.x, next.y), h = level(c), z0 = o.z + d.z * t, z1 = o.z + d.z * leave;
    if (z0 > HIGHEST + 2. && d.z > 0.) return false;
    if (z0 < h - 1e-4 && i > 0) { hit = Hit(t, side, BLOCK, c, h); return true; }
    float who = standing(c);
    if (who != 0. && min(z0, z1) < h + PIECE * 1.06) {
      float u = t; vec3 at = vec3(c + .5, h);
      for (int k = 0; k < 90 && u < leave; k++) {
        vec3 p = o + d * u - at; float e = piece(p, who);
        if (e < .0008 + .0002 * u) {
          vec2 q = vec2(.002, -.002);
          vec3 n = normalize(q.xyy * piece(p + q.xyy, who) + q.yyx * piece(p + q.yyx, who) + q.yxy * piece(p + q.yxy, who) + q.xxx * piece(p + q.xxx, who));
          hit = Hit(u, n, who > 0. ? WHITE : BLACK, c, h); return true;
        }
        if (p.z < 0.) break;
        u += e;
      }
    }
    if (z1 < h) { hit = Hit((h - o.z) / d.z, vec3(0, 0, 1), BLOCK, c, h); return true; }
    if (leave > far) return false;
    t = leave;
    if (next.x < next.y) { c.x += s.x; next.x += inv.x; side = vec3(-s.x, 0, 0); } else { c.y += s.y; next.y += inv.y; side = vec3(0, -s.y, 0); }
  }
  return false;
}
vec3 sky(vec3 d, bool disk) {
  float e = max(d.z, 0.), near = max(dot(d, DISK), 0.);
  vec3 c = mix(vec3(.230, .084, .048), vec3(.034, .028, .038), 1. - exp(-e * 5.2));
  c += vec3(.42, .135, .052) * pow(near, 9.) * exp(-e * 2.2) + vec3(1.0, .34, .11) * pow(near, 110.) * .35;
  // Thin bands of cloud, lit from below.
  float az = atan(d.x, d.y), w = fbm(vec2(az * 3.2 + 2., e * 21. + .6 * noise(vec2(az * 5., 3.))), 5);
  c *= mix(1., .48, smoothstep(.46, .72, w) * smoothstep(.02, .10, e));
  c += vec3(.34, .115, .040) * smoothstep(.46, .56, w) * smoothstep(.70, .54, w) * smoothstep(.02, .07, e) * exp(-e * 4.5) * (.25 + 1.1 * pow(near, 5.));
  // The other half of the sky is already blue: it fills the shaded sides.
  c += vec3(.170, .150, .205) * smoothstep(.15, -.55, d.y) * smoothstep(-.1, .5, d.z + .25);
  // Orange, not white: the page's veil turns a pale disk green.
  if (disk) c = mix(c, vec3(1.75, .56, .17), smoothstep(.99945, .99966, dot(d, DISK)));
  return c;
}
vec3 wood(vec3 p, Hit hit) {
  vec2 c = hit.c; bool dark = mod(c.x + c.y, 2.) < .5; float s = hash21(c + 40.);
  vec2 g = hit.n.z > .5 ? (dark ? p.xy : p.yx) : vec2(p.z * .9, hit.n.x != 0. ? p.y : p.x);
  float w = fbm(vec2(g.x * 1.2 + s * 30., g.y * 16. + 2. * fbm(g * vec2(.8, 2.) + s * 9., 3)), 4);
  vec3 al = dark ? mix(hex(0x6e4227), hex(0xa86f48), w) : mix(hex(0xc79f6c), hex(0xeed3a6), w);
  return al * (.80 + .4 * s);
}

vec4 render(vec2 px) {
  vec2 uv = (px - .5 * iResolution) / iResolution.y;
  vec3 o = vec3(0, -8.6, 4.15), at = vec3(0, 1.5, 2.98);
  vec3 f = normalize(at - o), rgt = normalize(cross(f, vec3(0, 0, 1))), up = cross(rgt, f);
  vec3 d = normalize(f + (rgt * uv.x + up * uv.y) * .645);
  float a = 2. * PI * rnd(), lens = .085 * sqrt(rnd()); vec3 focus = o + d * 10.8;
  o += (rgt * cos(a) + up * sin(a)) * lens; d = normalize(focus - o);
  vec3 sum = vec3(0), thr = vec3(1), haze = vec3(0); float clear = 1.;
  for (int b = 0; b < 4; b++) {
    Hit hit;
    if (!march(o, d, 130., hit)) { sum += thr * sky(d, b == 0); break; }
    vec3 p = o + d * hit.t, n = hit.n, al; float gloss = .05, blur = .10;
    if (b == 0) {
      // Evening mist in the valley, brighter toward the sun.
      clear = exp(-max(hit.t - 11., 0.) * .020 * (.35 + exp(-max(p.z, 0.) * .42)));
      haze = sky(normalize(vec3(d.xy, .035)), false) * .92;
    }
    if (hit.m == BLOCK) {
      vec2 e = p.xy - hit.c - .5; al = wood(p, hit);
      // The edges are rounded off a little.
      if (n.z > .5) {
        vec2 r = smoothstep(.455, .5, abs(e)) * sign(e) * .8; n = normalize(vec3(r, 1));
        al *= mix(1., .55, smoothstep(.485, .5, max(abs(e.x), abs(e.y))));
      } else {
        float along = n.x != 0. ? e.y : e.x; vec3 r = (n.x != 0. ? vec3(0, 1, 0) : vec3(1, 0, 0)) * sign(along) * smoothstep(.455, .5, abs(along)) * .8;
        n = normalize(n + r + vec3(0, 0, .9) * smoothstep(.05, 0., hit.h - p.z)); al *= .82;
      }
    } else {
      float v = fbm(p * vec3(9., 9., 2.), 3); blur = .05;
      al = hit.m == WHITE ? mix(hex(0xd9c6a2), hex(0xf3e6c8), v) : mix(hex(0x1b1310), hex(0x3a2820), v);
    }
    vec3 q = p + hit.n * .004;
    if (rnd() < gloss + .55 * pow(1. - clamp(dot(-d, n), 0., 1.), 5.)) {
      o = q; d = normalize(reflect(d, n) + blur * cosineDir(n)); if (dot(d, hit.n) < 0.) d = reflect(d, hit.n); continue;
    }
    vec3 L = coneDir(SUN, .022); Hit no;
    if (dot(n, L) > 0. && dot(hit.n, L) > 0. && !march(q, L, 60., no)) sum += thr * al * SUN_COLOR * dot(n, L);
    thr *= al; o = q; d = cosineDir(n); if (dot(d, hit.n) < 0.) d = reflect(d, hit.n);
  }
  sum = mix(haze, min(sum, vec3(3.)), clear);
  return vec4(sum, 1);
}
