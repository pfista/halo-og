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

struct forge_layout const *forge_host_layout(void);
int forge_install_guest(struct forge_layout const *layout);

#endif
