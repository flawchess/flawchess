// The shadow that a corner object of the Zen Garden casts on the veranda, whose boards are a picture of
// their own (zen_veranda.glsl). Include it after march() and SUN.
const vec3 BOARDS = vec3(.30, .20, .13);  // the light that the floor throws back at the object
vec4 shadowOnBoards(vec3 p) {
  int mat; vec3 q = p + vec3(0, 0, .004), l = coneDir(SUN, .02), s = cosineDir(vec3(0, 0, 1));
  float sun = march(q, l, 12., mat) < 0. ? 1. : 0., open = march(q, s, 12., mat) < 0. ? 1. : 0.;
  // .74 instead of 1: the page blends in display color, where the same cover looks darker than in light.
  return vec4(0, 0, 0, .74 * (1. - .66 * sun - .34 * open));
}
