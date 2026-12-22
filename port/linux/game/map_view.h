/* Finds the places a map looks its best from, for the picture the map list
   shows of it (docs/community-maps.md, tools/map_pictures.py). */
#ifndef HALO_OG_MAP_VIEW_H
#define HALO_OG_MAP_VIEW_H

struct observer_command;

/* Console "view": finds them and says how many there are. "view <n>" looks
   from that one, from 1, with the HUD off; "view 0" ends it. */
int map_view_command(char const *argument, char *reply, int size);
int map_view_showing(void);
int map_view_camera(struct observer_command *command);

#endif
