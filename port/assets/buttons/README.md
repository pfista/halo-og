# Controller button redraws

Eight textures for **Asset Quality: Upres**, each eight times the size of the
bitmap of the Xbox maps it stands for. The game draws them in place of that
bitmap, at the size and place its tags give
([Upres assets](../../docs/high-resolution-hud.md)).

| Texture | Stands for | Seen |
| --- | --- | --- |
| `a_butn`, `b_butn`, `x_butn`, `y_butn` | `ui\shell\bitmaps\<name>` (ui.map) | Beside the menus' key labels: A SELECT, B BACK, X DELETE, Y CREATE NEW |
| `a_butn_sm`, `b_butn_sm` | `ui\shell\bitmaps\<name>` (every map) | Dialogs, Pause and the settings pages |
| `hud_msg_icons_sm` | Four sprites of `ui\hud\bitmaps\hud_msg_icons_sm` | Buttons set in the menus' text |
| `hud_msg_icons` | Five sprites of `ui\hud\bitmaps\combined\hud_msg_icons` | Buttons in a game's prompts, such as "Press X to enter driver seat of Warthog" |

The redraws in `svg/` are by saulob, taken with the first seven textures from
OpenCE `c72962a73` and `775015e87`, which were published under CC0. Each is a
tilted oval with its letter. The letters are drawn shapes placed where the
map's own letters are; no typeface is used.

`hud_msg_icons` is Halo OG's addition, made from the same ovals and letters.
On the Xbox a prompt's button is one white oval with the letter cut out, which
the game tints with the colour the map gives that button. The texture keeps
that method: it holds only those stencils, and the game lays them over the
sheet's own art, enlarged, so the tint, size and place of every icon stay the
map's. OpenCE's separate coloured button pictures, button styles, and trigger
and thumbstick pictures are not here.

`buttons.json` records each bitmap's size, format and the CRC-32 of its first
mip level in the English Xbox maps; a bitmap with other pixels keeps its own
art. `tools/test_menu_assets.py` checks those against local maps when they are
available. Rebuild with `tools/button_assets.py` (rsvg-convert or the resvg-py
package, Pillow, NumPy and SciPy). OpenCE's seven PNGs were drawn with
rsvg-convert and are kept byte for byte; `hud_msg_icons__0.png` was drawn with
resvg-py.
