/* The markers a match is played on: flags, ball starts, hills, race gates and
   teleporters. No engine types, so the rules can be tested on their own. */
#ifndef HALO_OG_FORGE_GOALS_H
#define HALO_OG_FORGE_GOALS_H

#include "forge_layout.h"

/* The scenario's own numbers for its markers (netgame_flag_type) and for the
   game types (game_engine_ctf and on); forge_world.c checks both. */
enum
{
	MARKER_FLAG = 0, MARKER_BALL = 2, MARKER_GATE = 3, MARKER_ENTRANCE = 6, MARKER_EXIT = 7, MARKER_HILL = 8,
	PLAY_CTF = 1, PLAY_ODDBALL = 3, PLAY_KING = 4, PLAY_RACE = 5
};

enum
{
	FORGE_MARKERS = 640,
	FORGE_HILL_CORNERS = 8,
	FORGE_MAXIMUM_BALLS = 16,
	FORGE_MAXIMUM_HILLS = 16,
	FORGE_MAXIMUM_GATES = 32,
	/* A layout's teleporter links are numbered past any the map has. */
	FORGE_LINK_BASE = 1000
};

struct forge_marker
{
	float x, y, z, facing;
	short type, id;
};

struct forge_start
{
	float x, y, z;
	int team;
};

/* The marker type an objective places, or -1. */
int forge_goal_marker(unsigned asset);
/* The only game type an objective belongs to, or 0. */
int forge_goal_mode(unsigned asset);
/* Its place among the layout's own of its kind, from 0. */
int forge_goal_order(struct forge_layout const *layout, int piece);
int forge_goal_count(struct forge_layout const *layout, unsigned asset);
float forge_hill_radius(int value);
/* Too many of a kind, or a second flag for a team. */
int forge_goals_fit(struct forge_layout const *layout);

/* The map's markers, less each kind the layout places itself, and the
   layout's. Returns the count, or -1 if there is no room. */
int forge_goals_merge(struct forge_marker *out, struct forge_marker const *map, int map_count,
	struct forge_layout const *layout, int mode);
/* A converted map may lack what a game type needs. Make it from where its
   players start, the same on every machine. Returns the new count. */
int forge_goals_complete(struct forge_marker *out, int count, struct forge_start const *starts,
	int start_count, int mode);

#endif
