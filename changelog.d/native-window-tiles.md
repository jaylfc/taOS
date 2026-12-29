### Fixed

- Native desktop: windows stacked by tiling (drag to the top or bottom edge or a corner, or Super+Up and Super+Down)
  now get equal heights in the space between the bar and the dock. Before, a top/bottom split you had dragged once
  was kept for later windows while anything was still tiled, so a new window could take 90% of the height and leave the
  one below a sliver. A split you drag now lasts while the same windows stay tiled. A window with a large minimum
  height gets that height and its neighbour the rest.
- Known limits: KWin's tiling stacks two windows, not three. Custom tile layouts (Meta+T) and left and right splits
  are unchanged. Takes effect after the desktop update and signing out and in again. No settings or data changes.
