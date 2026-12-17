# Phase 273: legs that stay open after the merge

## U-1 Arrow input on a real phone (AC-14, owner). Done (2026-12-17, with Phase 282's L-5)

On a real phone, as a beta user, play one Threat Check session at `/train/threat-check` and judge whether
drawing an arrow within the 10 seconds is comfortable, by drag and by tap-tap (tap the opponent's piece,
then the target square).

Look at:

- Does a drag start reliably on the piece, also near the board's edge, and does the page stay still?
- Does tap-tap feel faster than the drag? Is the selected piece clearly marked?
- Is the No threat button reachable with the thumb without covering the board?
- Does the 10 s clock leave enough time on a phone, counted from the end of the move animation?
- A promotion: an arrow onto the last rank is taken as a queen.

Claude's part is done in same-origin iframes at 375x647, 375x553, 475x663, 704x845, 933x617 and 816x528
(no overflow, the answer button above the bottom bar at every size). It says nothing about touch comfort.

Blocks: the public launch (Phase 282, seed P2-9), not the beta tab.
