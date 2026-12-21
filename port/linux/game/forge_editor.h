#ifndef HALO_OG_FORGE_EDITOR_H
#define HALO_OG_FORGE_EDITOR_H

#include "forge_world.h"

enum forge_page { FLY, PALETTE, TOOLS, SAVE, LOAD, CONFIRM, PROPERTIES, MODES };
enum { DAMAGED_SLOT = -2 };
enum forge_action { PLAY, GAME_TYPES, SHARE, GRID, UNDO, REDO, SAVE_AS, OPEN, CLEAR, ACTION_COUNT };

struct forge_editor
{
	int active, initialized, holding, valid, target, source;
	int page, row, category, asset, slot, grid, confirm, rotating;
	int sharing, wait_for_rise_release, filter, private_game;
	int slots[FORGE_SLOT_COUNT];
	unsigned held;
	real reach, notice_seconds, repeat;
	char notice[80];
	real_point3d eye;
	real_euler_angles2d look;
	real_matrix4x3 camera;
	struct forge_piece piece, before_properties;
};

struct forge_editor const *forge_editor_state(void);
int forge_category_asset(int category, int row);
int forge_category_count(int category);
int forge_menu_rows(void);
int forge_tool_action(int row);

#endif
