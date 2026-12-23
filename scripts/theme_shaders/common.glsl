// Shared by the scenes of the light themes: noise, distance functions, sampling.
const float PI = 3.14159265;
mat2 rot(float a) { float c = cos(a), s = sin(a); return mat2(c, s, -s, c); }
float hash1(float n) { return fract(sin(n * 127.1 + 3.7) * 43758.5453); }
float hash21(vec2 p) { vec3 q = fract(vec3(p.xyx) * 0.1031); q += dot(q, q.yzx + 33.33); return fract((q.x + q.y) * q.z); }
vec2 hash22(vec2 p) { vec3 q = fract(vec3(p.xyx) * vec3(0.1031, 0.1030, 0.0973)); q += dot(q, q.yzx + 33.33); return fract((q.xx + q.yz) * q.zy); }
float hash31(vec3 p) { p = fract(p * 0.1031); p += dot(p, p.zyx + 31.32); return fract((p.x + p.y) * p.z); }
vec3 hash33(vec3 p) { p = fract(p * vec3(0.1031, 0.1030, 0.0973)); p += dot(p, p.yxz + 33.33); return fract((p.xxy + p.yxx) * p.zyx); }
float noise(vec2 p) {
  vec2 i = floor(p), f = fract(p); f = f * f * f * (f * (f * 6. - 15.) + 10.);
  return mix(mix(hash21(i), hash21(i + vec2(1, 0)), f.x), mix(hash21(i + vec2(0, 1)), hash21(i + vec2(1, 1)), f.x), f.y);
}
float noise(vec3 p) {
  vec3 i = floor(p), f = fract(p); f = f * f * (3. - 2. * f);
  return mix(mix(mix(hash31(i), hash31(i + vec3(1, 0, 0)), f.x), mix(hash31(i + vec3(0, 1, 0)), hash31(i + vec3(1, 1, 0)), f.x), f.y),
             mix(mix(hash31(i + vec3(0, 0, 1)), hash31(i + vec3(1, 0, 1)), f.x), mix(hash31(i + vec3(0, 1, 1)), hash31(i + vec3(1, 1, 1)), f.x), f.y), f.z);
}
float fbm(vec2 p, int n) { float s = 0., a = .5; for (int i = 0; i < n; i++) { s += a * noise(p); p = rot(.65) * p * 2.03 + 17.3; a *= .5; } return s / (1. - 2. * a) * 1.; }
float fbm(vec3 p, int n) { float s = 0., a = .5; for (int i = 0; i < n; i++) { s += a * noise(p); p = p * 2.03 + 17.3; p.xy *= rot(.65); p.yz *= rot(.4); a *= .5; } return s / (1. - 2. * a) * 1.; }
// Distance to the nearest and the second nearest cell point.
vec2 cells(vec2 p) {
  vec2 i = floor(p), f = fract(p); vec2 d = vec2(9);
  for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++) {
    vec2 g = vec2(x, y); float e = length(g + hash22(i + g) - f);
    if (e < d.x) d = vec2(e, d.x); else if (e < d.y) d.y = e;
  }
  return d;
}
float smin(float a, float b, float k) { float h = max(k - abs(a - b), 0.) / k; return min(a, b) - h * h * k * .25; }
float smax(float a, float b, float k) { return -smin(-a, -b, k); }
float sdBox(vec3 p, vec3 b, float r) { vec3 q = abs(p) - b + r; return length(max(q, 0.)) + min(max(q.x, max(q.y, q.z)), 0.) - r; }
float sdBox2(vec2 p, vec2 b, float r) { vec2 q = abs(p) - b + r; return length(max(q, 0.)) + min(max(q.x, q.y), 0.) - r; }
float sdRod(vec2 rh, float r, float h, float e) { vec2 q = abs(rh) - vec2(r, h) + e; return length(max(q, 0.)) + min(max(q.x, q.y), 0.) - e; }
float sdSeg(vec3 p, vec3 a, vec3 b, float r) { vec3 q = p - a, d = b - a; return length(q - d * clamp(dot(q, d) / dot(d, d), 0., 1.)) - r; }
mat3 basis(vec3 n) { vec3 t = normalize(abs(n.z) < .9 ? cross(n, vec3(0, 0, 1)) : cross(n, vec3(1, 0, 0))); return mat3(t, cross(n, t), n); }
vec3 cosineDir(vec3 n) { float u = rnd(), a = 2. * PI * rnd(); float r = sqrt(u); return basis(n) * vec3(r * cos(a), r * sin(a), sqrt(1. - u)); }
vec3 coneDir(vec3 d, float w) { float a = 2. * PI * rnd(), r = w * sqrt(rnd()); return normalize(d + basis(d) * vec3(r * cos(a), r * sin(a), 0)); }
vec3 hex(int c) { return pow(vec3(c >> 16 & 255, c >> 8 & 255, c & 255) / 255., vec3(2.2)); }
