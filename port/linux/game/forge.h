#ifndef HALO_OG_FORGE_H
#define HALO_OG_FORGE_H

struct observer_command;
struct forge_layout;

int forge_can_edit(void);
int forge_can_copy(void);
int forge_copy_guest(void);
int forge_editing(void);
void forge_enter(void);
void forge_dispose(void);
int forge_camera(short local, float dt, struct observer_command *command);
void forge_draw(void);
void forge_update(void);

/* Before the rules start: the objectives this match is played on. */
void forge_prepare_map(char const *map);

/* The host's layout for the match in progress, or the one about to start. */
struct forge_layout const *forge_host_layout(void);
/* The host picks a saved layout with the map; slot -1 picks the map alone. */
void forge_choose(char const *map, unsigned char const *base, int slot);
/* The picked slot, from 1, if this is its map, and its layout; or 0. */
int forge_choice(char const *map, struct forge_layout *layout);
void forge_skip_choice(int skip);
/* A guest keeps the host's layout until its map has loaded. */
void forge_receive(struct forge_layout const *layout);
int forge_received(void);
int forge_install_guest(void);

#endif
