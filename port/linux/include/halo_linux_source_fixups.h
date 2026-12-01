/*
HALO_LINUX_SOURCE_FIXUPS.H

The port's functions that the game's sources call, declared for them.
*/

#ifndef __HALO_LINUX_SOURCE_FIXUPS_H
#define __HALO_LINUX_SOURCE_FIXUPS_H

/* frames between the 30 Hz ticks (port/linux/game/render_interpolation.c);
the platform layer reads the display.interpolation setting */
struct observer_result;
struct render_camera;
struct real_matrix4x3;
union real_point3d;
union real_vector3d;
void render_interpolation_object_point(long object_index, union real_point3d *point);
int render_interpolation_scope_forward(short player, union real_vector3d *forward);
int halo_interpolation_enabled(void);
void sound_listener_motion_reset(short local_player_index);
/* how many times farther than on the Xbox models keep their detail and
particles are drawn (display.detail_distance; port/linux/game/detail_distance.c) */
void halo_detail_distance_refresh(void);
float halo_detail_distance(void);
/* console "press <button>": a scripted press of controller 1, for automated
menu checks (port/linux/src/xinput_sdl.c) */
int test_input_press(const char *name);
int test_input_presses_pending(void);
float game_time_get_tick_fraction(void);
void render_interpolation_cut(void);
void render_interpolation_tick(void);
void render_interpolation_reset(void);
void render_interpolation_frame_begin(void);
void render_interpolation_frame_end(void);
float render_interpolation_fraction(void);
struct real_matrix4x3 *render_interpolation_object_node_matrices(long object_index);
struct observer_result const *render_interpolation_camera(short local_player_index,
	struct observer_result const *observer);
void render_interpolation_first_person_cut(short local_player_index);
void render_interpolation_first_person(short local_player_index, long weapon_index,
	long animation_graph_index, struct real_matrix4x3 *node_matrices,
	short node_count, struct render_camera const *camera);
float render_interpolation_game_time_sec(long ticks);

/* the width of the screen the game draws, 480 lines tall: the device's or
the display's shape, or 640 (port/linux/src/d3d8_gl.c) */
long halo_screen_width(void);
/* the screen's pixels to each of the game's 480 lines (the renderer adapters) */
float halo_screen_pixel_scale(void);
/* takes up a new width between frames (F11); returns the width */
long halo_screen_commit(void);
/* while TRUE, drawing shifts right to center 640-column layouts */
void halo_screen_ui_offset(unsigned char centered);
/* the mouse in the menus (source/interface/ui_widget.c) */
#include "halo_ui_pointer.h"

#endif
