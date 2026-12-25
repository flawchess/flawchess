# Prompts of the FlawChess Valley drawings

The pictures in this folder were drawn by the image model of the bot portraits (`google:gemini-3.1-flash-image`, see `scripts/gen_persona_avatars.py`), chosen by eye from two to four drafts each. The model draws something else every time, so a prompt reproduces the style, not the picture: these files are the source, and `scripts/gen_flawchess_valley_theme_art.py` builds the app's art from them.

## `valley.webp`

**valley-b** (16:9, 4K; references: bots-sheet.png, valley-a-1.png)

> Wide establishing illustration of BOT VALLEY, the summer village where the cartoon animals of the first attached sheet live. The second attached picture is an earlier draft of the same valley: keep its drawing style, light and colors, but compose the picture anew as described here. It must look drawn by the very same artist as the attached portraits: clean bold black outlines with slightly varying line weight, warm flat cel-shading with soft gradient highlights, rounded chunky friendly shapes, rich natural colors. Early afternoon in high summer, blue sky with a few puffy cel-shaded clouds, rounded lush hills.
> 
> COMPOSITION (positions in percent of the picture's width from the left): only the outer fifths of the picture are seen clearly later, so everything charming is there and drawn LARGE; the middle is calm.
> FAR LEFT (0 to 20): the thick trunk of a gigantic old oak, partly cut off by the left edge, its leaves along the upper left edge. In its fork a wooden tree house with a deck, where Gus the Gorilla sits; Talon the Falcon perches on the roof ridge. A strong branch reaches to the right below the tree house at 18 percent, with NOTHING hanging from it. At the foot of the tree a door in the trunk with Pip the Ant carrying a white chess pawn on her shoulder, and Dig the Mole with his beret looking out of a molehill. These all stand above the lowest third of the picture.
> LEFT OF THE MIDDLE (21 to 36): on a steep hill a crooked little castle tower with a pointed roof and small bat wings (Vlad the Bat hangs upside down from its balcony); below it a cottage whose roof is a huge black witch hat with a violet band and a gold buckle (Onyx the Cat sits at its door); a small pond with Gwen the Gosling and her saucepan helmet.
> MIDDLE (36 to 64): calm: soft distant hills, an open meadow, and in it a large chessboard mown into the lawn in perspective, with a few big chess pieces in correct Staunton shapes.
> RIGHT OF THE MIDDLE (64 to 79): a river that comes down in curves from the mountains into a small bay with a little pirate ship at a jetty; Otto the Otter floats on his back in the river.
> FAR RIGHT (80 to 100): high up a snowy peak and below it on a snow field an igloo with Nell the Penguin in her knitted hat beside it; under that a log cabin with a smoking chimney and Timber the Beaver with his yellow hard hat; under that a giant snail shell turned into a house with a round door, where Sheldon the Snail with his nightcap looks out, and next to it a big rusty tin can with a window and a flower box, where Tuck the Hermit Crab looks out. All of this stands above the lowest third of the picture.
> LOWEST THIRD over the whole width: only a simple sunny meadow with a sandy path and a few tufts of grass and small flowers, no animals, no buildings.
> 
> The picture fills the whole frame edge to edge. No white or pale panels, no text, no letters, no writing on signs, no watermark, no picture frame, no comic panels.

**valley-c** (16:9, 4K; references: valley-b-3.png, bots-sheet.png)

> Edit the attached picture. Keep everything that is not mentioned exactly as it is: the drawing style, outlines, colors, light, positions and sizes. The second picture is the character sheet of the animals. Changes:
> 1. LOWER LEFT: remove the ant with the pawn, the door in the tree trunk and the yellow and pink flowers. The trunk simply ends in its roots and in front of it is plain sunny meadow. The mole in his molehill stays.
> 2. LOWER RIGHT: the rusty tin can is much smaller and stands further up and further back on the grass, to the right of the snail shell house, whole and upright, with its open jagged lid on top, its window and its flower box; Tuck the Hermit Crab (orange, inside the can) looks out of its window. The snail shell house also moves a little up. Below them, in the lowest quarter of the picture, is only plain sunny meadow, without stones, animals or buildings.
> 3. On the mown chessboard in the middle, Pip the Ant from the sheet carries a white pawn on her shoulder to its square, about as big as the pieces there.
> 4. On the green hill to the right of the chessboard sits Boris the Bear from the sheet with his green knitted hat and his honey pot, small.
> 5. Riko the Raccoon from the sheet peeks around the left side of the house with the witch hat, small.
> The picture fills the whole frame. No text, no letters.

**valley-d** (16:9, 4K; references: valley-c-3.png)

> Edit the attached picture. Keep everything that is not mentioned exactly as it is: the drawing style, outlines, colors, light, positions and sizes. Changes:
> 1. Remove the rusty tin can with its lid, window and flower box from the lower right corner, and remove the orange crab in front of it. There is only the green hill, a low bush at the right edge and plain meadow now. The log cabin and the fir trees above it stay.
> 2. In the middle of the meadow, on the left bank of the river and to the right of the duck pond, stands a small open rusty tin can, about as big as the duck pond is high, with its jagged lid folded up, and the orange hermit crab looks out over its rim.
> 3. The snail with the nightcap and its snail shell house are a little smaller and stand a little higher up, so that the meadow below them is wider and empty; the stepping stones and the grass around them move along.
> The picture fills the whole frame. No text, no letters.

## `sheldon.webp`

**sheldon** (1:1, 1K; references: the square of `valley.webp` from (1780, 800) to (2420, 1440), wall-800.webp on magenta)

> Edit the first attached picture, a detail of a larger illustration. Keep everything that is not mentioned exactly as it is: the drawing style, outlines, colors, light, positions and sizes. The snail shell is a house, but its owner wrongly sticks out of the ground beside it. Remove the snail's body completely: the head and neck to the left of the door, and the beige foot and tail that run along the bottom of the shell. There is only bush and meadow there now, and the shell house stands directly on the grass. Instead, the round-topped wooden door is wide open, swung outward to the left on its hinges, and Sheldon the Snail (second attached picture: same face, same lavender nightcap) looks out of the dark doorway from inside his house: only his head with the nightcap and a bit of his neck, sleepy and content, clearly inside the door frame. The spiral shell, the bushes, the meadow, the river, the stepping stones and the tufts of grass stay exactly where they are. No text, no letters.

The front of the house was cut out of the result at the scale of `valley.webp`; the art script lays it over the valley (`SHELDON_AT`). A last bit of the beige foot between door frame and shell was painted green by hand.

## `vix.webp, vix-blink.webp`

**vix** (1:1, 2K; references: trickster-1200.webp, bots-sheet.png)

> Vix the Fox, the character of the first attached portrait (same face, same black bow tie, same colors), full body, sitting on a small wooden stool behind a round tree stump that serves as a table. On the stump stands a chessboard in perspective with a few white and black chess pieces of a middlegame in correct Staunton shapes. She looks to the RIGHT, toward an opponent far outside the picture, with a sly half smile and one raised eyebrow, chin resting on one paw, the other paw holding a black knight just above the board; her big bushy tail with a white tip curls up behind her on the left. A little grass and two daisies grow at the foot of the stump. It must look drawn by the very same artist as the attached portraits: clean bold black outlines with slightly varying line weight, warm flat cel-shading with soft gradient highlights, rounded chunky friendly shapes, rich natural colors. The whole group is compact, fills the frame, and stands on the lower edge of the picture; nothing is cut off. The background is a single flat solid magenta (#FF00FF) without gradients, shadows or props; it gets cut out. No magenta or pink reflections on the drawing. No text, no letters, no watermark.

**vix-blink** (1:1, 2K; references: vix-1.png)

> Edit the attached picture. Keep everything that is not mentioned exactly as it is: the drawing style, outlines, colors, light, positions and sizes. The only change: both eyes are closed, a relaxed blink: orange eyelids in the color of the face and one bold curved black lash line per eye. The eyebrows, the smile and everything else stay exactly where they are. The background is a single flat solid magenta (#FF00FF) without gradients, shadows or props; it gets cut out. No magenta or pink reflections on the drawing. No text, no letters, no watermark.

## `hilda.webp, hilda-blink.webp`

**hilda** (1:1, 2K; references: wall-1800.webp, bots-sheet.png)

> Hilda the Hippo, the character of the first attached portrait (same face, same gold earring, same colors), full body, sitting broad and comfortable in a wicker garden chair behind a small round garden table. On the table stand a chessboard in perspective with a few white and black chess pieces of a middlegame in correct Staunton shapes, and a white teapot with small blue flowers. She looks to the LEFT, toward an opponent far outside the picture, calm and completely unimpressed with a small smile, and holds her white teacup in one hand in front of her chest. No steam. A little grass and two daisies grow at the foot of the table. It must look drawn by the very same artist as the attached portraits: clean bold black outlines with slightly varying line weight, warm flat cel-shading with soft gradient highlights, rounded chunky friendly shapes, rich natural colors. The whole group is compact, fills the frame, and stands on the lower edge of the picture; nothing is cut off. The background is a single flat solid magenta (#FF00FF) without gradients, shadows or props; it gets cut out. No magenta or pink reflections on the drawing. No text, no letters, no watermark.

**hilda-c** (1:1, 2K; references: hilda-2.png)

> Edit the attached picture. Keep everything that is not mentioned exactly as it is: the drawing style, outlines, colors, light, positions and sizes. Remove the green ground: the flat grass ellipse and its dark green shadow under the chair and the table become the same flat solid magenta (#FF00FF) as the background. The tufts of grass and the daisies stay. The background is a single flat solid magenta (#FF00FF) without gradients, shadows or props; it gets cut out. No magenta or pink reflections on the drawing. No text, no letters, no watermark.

**hilda-blink** (1:1, 2K; references: hilda-c-1.png)

> Edit the attached picture. Keep everything that is not mentioned exactly as it is: the drawing style, outlines, colors, light, positions and sizes. The only change: both eyes are closed, a slow relaxed blink: eyelids in the grey of the face and one bold curved black lash line per eye. The brows, the smile, the cup and everything else stay exactly where they are. The background is a single flat solid magenta (#FF00FF) without gradients, shadows or props; it gets cut out. No magenta or pink reflections on the drawing. No text, no letters, no watermark.

## `balloon.webp`

**balloon** (3:4, 1K; references: wall-1500.webp, bots-sheet.png)

> A small hot-air balloon, seen from slightly below, whole and centered with empty space around it. The envelope is round and plump with vertical gores in cream white and warm red, and a band of black and white checkerboard squares around its middle. In the wicker basket stands Mira the Meerkat, the character of the first attached portrait, and looks to the right through her brass binoculars. It must look drawn by the very same artist as the attached portraits: clean bold black outlines with slightly varying line weight, warm flat cel-shading with soft gradient highlights, rounded chunky friendly shapes, rich natural colors. The background is a single flat solid magenta (#FF00FF) without gradients, shadows or props; it gets cut out. No magenta or pink reflections on the drawing. No text, no letters, no watermark.

## `coco.webp`

**coco** (2:3, 1K; references: trickster-600.webp, bots-sheet.png)

> Coco the Monkey, the character of the first attached portrait, full body, sitting on a simple wooden swing and laughing with joy, legs stretched forward, seen from the side in three-quarter view, facing right. She holds the two long parallel ropes, which run straight and exactly vertical up to the upper edge of the picture; the upper half of the picture shows only the two ropes. A half peeled banana is in her foot. It must look drawn by the very same artist as the attached portraits: clean bold black outlines with slightly varying line weight, warm flat cel-shading with soft gradient highlights, rounded chunky friendly shapes, rich natural colors. The picture shows nothing else: no branch, no tree. The background is a single flat solid magenta (#FF00FF) without gradients, shadows or props; it gets cut out. No magenta or pink reflections on the drawing. No text, no letters, no watermark.

## `ziggy.webp`

**ziggy** (1:1, 1K; references: attacker-800.webp, bots-sheet.png)

> Ziggy the Wasp, the character of the first attached portrait, full body, flying to the right in side view, leaning forward, small arms stretched out like a racing pilot, goggles pushed up on the forehead, two pairs of pale blue see-through wings raised above the back, a pointed stinger behind. Centered, whole, with empty space around. It must look drawn by the very same artist as the attached portraits: clean bold black outlines with slightly varying line weight, warm flat cel-shading with soft gradient highlights, rounded chunky friendly shapes, rich natural colors. The background is a single flat solid magenta (#FF00FF) without gradients, shadows or props; it gets cut out. No magenta or pink reflections on the drawing. No text, no letters, no watermark.

## `pieces.webp`

**pieces** (3:2, 2K; references: bots-sheet.png, personas-source/style-reference-horse.png)

> A set of six white chess pieces for a chess app, in one row with equal gaps on one common base line, in this order from left to right: king, queen, rook, bishop, knight, pawn. Strictly flat side view like the diagram pieces of a chess app, instantly readable when very small: the king with a cross, the queen with a crown of five points with balls, the rook with three battlements, the bishop with a slit in its mitre, the knight a horse's head that looks to the LEFT with a mane and one big expressive cartoon eye with a determined brow, the pawn with a round head. Chunky, plump, slightly exaggerated cartoon proportions, wide sturdy bases. Color: warm ivory. It must look drawn by the very same artist as the attached portraits: clean bold black outlines with slightly varying line weight, warm flat cel-shading with soft gradient highlights, rounded chunky friendly shapes, rich natural colors. Thick black outlines. The king is only slightly taller than the others, the pawn is three quarters of his height. The background is a single flat solid magenta (#FF00FF) without gradients, shadows or props; it gets cut out. No magenta or pink reflections on the drawing. No text, no letters, no watermark.

**pieces-x** (21:9, 4K; references: row.png, pieces-2.png, bots-sheet.png)

> Six white chess pieces for a chess app in one row on one base line with wide gaps: king, queen, rook, bishop, knight, pawn. The FIRST attached picture gives the PROPORTIONS: keep these squat, wide silhouettes, the widths, the heights and the gaps, almost as if you traced them; every piece is about as wide as it is tall. The SECOND attached picture gives the DRAWING STYLE: thick black outlines, warm ivory cel-shading with one hard shadow on the right and a soft highlight on the left. Do NOT copy its tall slender shapes.
> King: a plump cross on a wide crown. Queen: a wide crown with five points, each with a ball. Rook: wide tower with three battlements. Bishop: big round mitre with a slanted slit and a ball on top. Knight: a big horse's head with a mane, looking LEFT, with one big white cartoon eye and a determined brow. Pawn: a big round ball for a head on a short wide body. Every piece stands on one simple wide base. Few inner lines: they are shown very small. It must look drawn by the very same artist as the attached portraits: clean bold black outlines with slightly varying line weight, warm flat cel-shading with soft gradient highlights, rounded chunky friendly shapes, rich natural colors. The background is a single flat solid magenta (#FF00FF) without gradients, shadows or props; it gets cut out. No magenta or pink reflections on the drawing. No text, no letters, no watermark.

**pieces-y** (21:9, 4K; references: squat.png)

> The attached picture is a rough paste-up of six chess pieces for a chess app: king, queen, rook, bishop, knight, pawn. Redraw it cleanly at high resolution. Keep exactly the same silhouettes, the same squat proportions, heights, positions, gaps and the same colors. Clean up what the paste-up broke: even thick black outlines of one consistent weight on all six pieces, smooth curves, symmetrical bodies, one hard cel shadow on the right side and one soft highlight on the left. Simplify the lower bodies: between head and base only ONE collar ring, then a short stem, then the round foot on a flat base disk. The knight's eye keeps its determined look. The knight has the same ivory color as the others. The background is a single flat solid magenta (#FF00FF) without gradients, shadows or props; it gets cut out. No magenta or pink reflections on the drawing. No text, no letters, no watermark.

`bots-sheet.png` is a contact sheet of the 36 portraits in `frontend/src/assets/personas/`. Names like `valley-b-3.png` are drafts of the step before. The pieces' second step had the first draft's stems shortened by hand (a paste-up, `squat.png`), because the model kept drawing tall ones.
