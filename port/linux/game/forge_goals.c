#include "forge_goals.h"

enum { MOST_STARTS = 256, MADE_GATES = 8, MADE_BALLS = 4 };

int forge_goal_marker(unsigned asset)
{
	switch (asset)
	{
	case FORGE_RED_FLAG: case FORGE_BLUE_FLAG: return MARKER_FLAG;
	case FORGE_BALL: return MARKER_BALL;
	case FORGE_HILL: return MARKER_HILL;
	case FORGE_GATE: return MARKER_GATE;
	case FORGE_ENTRANCE: return MARKER_ENTRANCE;
	case FORGE_EXIT: return MARKER_EXIT;
	default: return -1;
	}
}

int forge_goal_mode(unsigned asset)
{
	switch (forge_goal_marker(asset))
	{
	case MARKER_FLAG: return PLAY_CTF;
	case MARKER_BALL: return PLAY_ODDBALL;
	case MARKER_HILL: return PLAY_KING;
	case MARKER_GATE: return PLAY_RACE;
	default: return 0;
	}
}

int forge_goal_order(struct forge_layout const *layout, int piece)
{
	int i, order = 0;
	for (i = 0; i < piece; i++) order += layout->pieces[i].asset == layout->pieces[piece].asset;
	return order;
}

int forge_goal_count(struct forge_layout const *layout, unsigned asset)
{
	int i, count = 0;
	for (i = 0; i < layout->count; i++) count += layout->pieces[i].asset == asset;
	return count;
}

float forge_hill_radius(int value)
{
	return 0.5f * (float)(value ? value : FORGE_DEFAULT_SIZE);
}

int forge_goals_fit(struct forge_layout const *layout)
{
	return forge_goal_count(layout, FORGE_RED_FLAG) <= 1 && forge_goal_count(layout, FORGE_BLUE_FLAG) <= 1 &&
		forge_goal_count(layout, FORGE_BALL) <= FORGE_MAXIMUM_BALLS &&
		forge_goal_count(layout, FORGE_HILL) <= FORGE_MAXIMUM_HILLS &&
		forge_goal_count(layout, FORGE_GATE) <= FORGE_MAXIMUM_GATES;
}

static int placed(struct forge_layout const *layout, struct forge_marker const *m)
{
	switch (m->type)
	{
	case MARKER_FLAG:
		return (m->id == 0 && forge_goal_count(layout, FORGE_RED_FLAG)) ||
			(m->id == 1 && forge_goal_count(layout, FORGE_BLUE_FLAG));
	case MARKER_BALL: return forge_goal_count(layout, FORGE_BALL) != 0;
	case MARKER_HILL: return forge_goal_count(layout, FORGE_HILL) != 0;
	case MARKER_GATE: return forge_goal_count(layout, FORGE_GATE) != 0;
	default: return 0;
	}
}

int forge_goals_merge(struct forge_marker *out, struct forge_marker const *map, int map_count,
	struct forge_layout const *layout, int mode)
{
	static float const corner[FORGE_HILL_CORNERS][2] = {
		{1.f, 0.f}, {.7071068f, .7071068f}, {0.f, 1.f}, {-.7071068f, .7071068f},
		{-1.f, 0.f}, {-.7071068f, -.7071068f}, {0.f, -1.f}, {.7071068f, -.7071068f}
	};
	int i, k, count = 0;
	for (i = 0; i < map_count; i++)
	{
		if (layout && placed(layout, map + i)) continue;
		if (count == FORGE_MARKERS) return -1;
		out[count++] = map[i];
	}
	for (i = 0; layout && i < layout->count; i++)
	{
		struct forge_piece const *p = layout->pieces + i;
		int type = forge_goal_marker(p->asset), corners = type == MARKER_HILL ? FORGE_HILL_CORNERS : 1;
		if (type < 0 || (p->mode && p->mode != mode)) continue;
		if (count + corners > FORGE_MARKERS) return -1;
		for (k = 0; k < corners; k++, count++)
		{
			struct forge_marker *m = out + count;
			m->x = (float)p->x / FORGE_UNITS;
			m->y = (float)p->y / FORGE_UNITS;
			m->z = (float)p->z / FORGE_UNITS;
			m->facing = (float)p->yaw * (6.2831853f / FORGE_TURN);
			m->type = (short)type;
			m->id = (short)(type == MARKER_FLAG ? p->asset == FORGE_BLUE_FLAG :
				type == MARKER_ENTRANCE || type == MARKER_EXIT ? FORGE_LINK_BASE + p->value :
				forge_goal_order(layout, i));
			if (type == MARKER_HILL)
			{
				m->x += corner[k][0] * forge_hill_radius(p->value);
				m->y += corner[k][1] * forge_hill_radius(p->value);
			}
		}
	}
	return count;
}

static float apart(struct forge_start const *a, struct forge_start const *b)
{
	float x = a->x - b->x, y = a->y - b->y, z = a->z - b->z;
	return x * x + y * y + z * z;
}

/* The start nearest the middle of a team's, or of everyone's (team -1). */
static int middle(struct forge_start const *starts, int count, int team)
{
	struct forge_start centre = {0.f, 0.f, 0.f, 0};
	int i, members = 0, best = -1;
	for (i = 0; i < count; i++)
		if (team < 0 || starts[i].team == team)
		{
			centre.x += starts[i].x;
			centre.y += starts[i].y;
			centre.z += starts[i].z;
			members++;
		}
	if (!members) return -1;
	centre.x /= (float)members;
	centre.y /= (float)members;
	centre.z /= (float)members;
	for (i = 0; i < count; i++)
		if ((team < 0 || starts[i].team == team) &&
			(best < 0 || apart(starts + i, &centre) < apart(starts + best, &centre))) best = i;
	return best;
}

/* Starts far from each other: each the furthest from those already chosen. */
static int spread(struct forge_start const *starts, int count, int *chosen, int wanted)
{
	int i, k, made = 0, far = middle(starts, count, -1);
	float best = -1.f;
	if (far < 0) return 0;
	for (i = 0, k = far; i < count; i++)
		if (apart(starts + i, starts + k) > best) { best = apart(starts + i, starts + k); far = i; }
	while (made < wanted)
	{
		chosen[made++] = far;
		best = -1.f;
		for (i = 0; i < count; i++)
		{
			float nearest = apart(starts + i, starts + chosen[0]);
			for (k = 1; k < made; k++)
				if (apart(starts + i, starts + chosen[k]) < nearest) nearest = apart(starts + i, starts + chosen[k]);
			if (nearest > best) { best = nearest; far = i; }
		}
		if (best < 4.f) break; /* two units from one already there */
	}
	return made;
}

/* Grows with the angle around the origin, without a library's rounding. */
static float turn(float x, float y)
{
	float width = (x < 0.f ? -x : x) + (y < 0.f ? -y : y), slope;
	if (width == 0.f) return 0.f;
	slope = x / width;
	return y < 0.f ? 3.f + slope : 1.f - slope;
}

static int add(struct forge_marker *out, int count, struct forge_start const *start, int type, int id)
{
	struct forge_marker *m = out + count;
	if (count == FORGE_MARKERS) return count;
	m->x = start->x;
	m->y = start->y;
	m->z = start->z;
	m->facing = 0.f;
	m->type = (short)type;
	m->id = (short)id;
	return count + 1;
}

int forge_goals_complete(struct forge_marker *out, int count, struct forge_start const *starts,
	int start_count, int mode)
{
	int type = mode == PLAY_CTF ? MARKER_FLAG : mode == PLAY_ODDBALL ? MARKER_BALL :
		mode == PLAY_KING ? MARKER_HILL : mode == PLAY_RACE ? MARKER_GATE : -1;
	int chosen[MADE_GATES], i, k, made, total = 0, lowest = 0;
	unsigned teams = 0;
	if (type < 0 || start_count <= 0) return count;
	if (start_count > MOST_STARTS) start_count = MOST_STARTS;
	for (i = 0; i < count; i++)
		if (out[i].type == type)
		{
			if (!total++ || out[i].id < lowest) lowest = out[i].id;
			if (out[i].id == 0 || out[i].id == 1) teams |= 1u << out[i].id;
		}
	if (type == MARKER_FLAG)
	{
		if (teams == 3) return count;
		made = spread(starts, start_count, chosen, 2);
		for (k = 0; k < 2; k++)
		{
			int home = middle(starts, start_count, k);
			if (teams & (1u << k)) continue;
			if (home < 0) home = chosen[k < made ? k : 0];
			count = add(out, count, starts + home, type, k);
		}
	}
	else if (type == MARKER_HILL)
	{
		/* The match opens on hill 0. */
		if (!total) return add(out, count, starts + middle(starts, start_count, -1), type, 0);
		if (lowest)
			for (i = 0; i < count; i++) if (out[i].type == type && out[i].id == lowest) out[i].id = 0;
	}
	else if (!total)
	{
		made = spread(starts, start_count, chosen, type == MARKER_GATE ? MADE_GATES : MADE_BALLS);
		if (type == MARKER_GATE)
		{
			/* A loop around the map, rather than back and forth across it. */
			float x = 0.f, y = 0.f;
			for (i = 0; i < made; i++) { x += starts[chosen[i]].x / (float)made; y += starts[chosen[i]].y / (float)made; }
			for (i = 1; i < made; i++)
				for (k = i; k > 0 && turn(starts[chosen[k]].x - x, starts[chosen[k]].y - y) <
					turn(starts[chosen[k - 1]].x - x, starts[chosen[k - 1]].y - y); k--)
				{
					int swap = chosen[k];
					chosen[k] = chosen[k - 1];
					chosen[k - 1] = swap;
				}
		}
		for (i = 0; i < made; i++) count = add(out, count, starts + chosen[i], type, i);
	}
	return count;
}
