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
// The knight is carved, not turned. iTex1 (scripts/theme_knight.py) shows it from the side: distance to
// the outline (r) and half the thickness (g). The ears and the turned foot are added here.
float knight(vec3 p) {
  float b = sdBox(p - vec3(.03, 0, .42), vec3(.26, .24, .44), .0); if (b > .15) return b;
  vec2 v[14] = vec2[14](vec2(0, 0), vec2(.205, 0), vec2(.212, .012), vec2(.212, .045), vec2(.203, .054), vec2(.207, .070), vec2(.196, .105), vec2(.160, .148), vec2(.132, .182), vec2(.120, .212), vec2(.128, .226), vec2(.128, .240), vec2(.118, .252), vec2(0, .254));
  float foot = turned(p, v, 14) - .004;
  vec4 h = texture(iTex1, clamp(vec2(p.x / .64 + .5, (p.z - .18) / .64), .002, .998));
  float body = smax(h.r, (abs(p.y) - h.g) * .8, .010);
  vec3 q = vec3(p.x, abs(p.y), p.z), root = vec3(-.062, .026, .725), tip = vec3(-.040, .044, .815);
  float w = clamp(dot(q - root, tip - root) / dot(tip - root, tip - root), 0., 1.);
  float ear = length((q - mix(root, tip, w)) * vec3(.75, 1., 1.)) - mix(.027, .005, w * w);
  ear = smax(ear, -(length(q - vec3(-.004, .058, .775)) - .034), .008);  // hollow in front
  return min(smin(foot, body, .010), smin(body, ear, .016)) * .7;
}
