/* Included by game_engine.c beside the vehicle veto. Snapshot positions once
 * per tick. A hypothetical death only omits a body from this snapshot. */
#include "performance_variant.h"
#include "spawn_predictions.h"

struct spawn_body
{
	long player, team;
	boolean alive;
	real_point3d origin;
	struct spawn_forecast ally;
};

struct spawn_candidate
{
	real_point3d position;
	real distances[4];
	double probability;
};

struct spawn_weight
{
	short index;
	double squared, share;
};

static struct spawn_body spawn_bodies[4];
static struct spawn_forecast enemy_forecasts[2];
static short spawn_body_count;

static int spawn_weight_descending(void const *a, void const *b)
{
	double x = ((struct spawn_weight const *)a)->squared;
	double y = ((struct spawn_weight const *)b)->squared;
	return (x < y) - (x > y);
}

/* Squaring the selector's rating * sqrt(U) gives a uniform draw on [0,w].
 * Between adjacent weights the CDF of the maximum scales as t^n, where n
 * draws still reach this interval. Each has an equal share of its mass.
 * Walk down for the mass, then back up for each start's cumulative chance.
 * Continuous odds approximate the game's finite draws without reading RNG. */
static void spawn_add_distribution(struct spawn_candidate *starts, short count,
	short team, short excluded, double fraction)
{
	static struct spawn_weight weights[MAXIMUM_OBJECT_NAMES_PER_SCENARIO];
	short i, n = 0;
	double cdf = 1, sum = 0;
	for (i = 0; i < count; ++i)
	{
		short j;
		real rating = 1, friendly = 0;
		for (j = 0; j < spawn_body_count; ++j)
		{
			boolean enemy = spawn_bodies[j].team != team;
			real d;
			if (j == excluded || !spawn_bodies[j].alive) continue;
			d = starts[i].distances[j];
			rating = spawn_distance_rating(rating, d, TRUE, enemy);
			if (!enemy) friendly = spawn_add_friendly(friendly, d);
		}
		rating *= spawn_friendly_multiplier(friendly);
		if (rating <= 0) continue;
		weights[n].index = i;
		weights[n++].squared = (double)rating * rating;
	}
	if (!n) return;
	qsort(weights, n, sizeof(*weights), spawn_weight_descending);
	for (i = 0; i < n; ++i)
	{
		double next = i + 1 == n ? 0 :
			cdf * pow(weights[i + 1].squared / weights[i].squared, i + 1);
		weights[i].share = (cdf - next) / (i + 1);
		cdf = next;
	}
	while (n)
	{
		--n;
		sum += weights[n].share;
		starts[weights[n].index].probability += sum * fraction;
	}
}

static void spawn_rank(struct spawn_forecast *result, struct spawn_candidate *starts,
	short count, short viewer)
{
	short i, j;
	real cutoff = 0;
	csmemset(result, 0, sizeof(*result));
	for (i = 0; i < count; ++i)
	{
		real p = (real)starts[i].probability;
		starts[i].probability = 0;
		if (viewer != NONE && starts[i].distances[viewer] <= 6.0f)
			result->nearby += p;
		if (p <= cutoff) continue;
		for (j = 0; j < SPAWN_PREDICTION_LIMIT && result->best[j].probability >= p; ++j) {}
		if (j == SPAWN_PREDICTION_LIMIT)
			cutoff = p;
		else
		{
			short k = SPAWN_PREDICTION_LIMIT - 1;
			cutoff = result->best[k].probability;
			for (; k > j; --k) result->best[k] = result->best[k - 1];
			result->best[j].position = starts[i].position;
			result->best[j].probability = p;
		}
	}
	/* Never single out three arbitrary locations from a map-wide tie. */
	for (j = 0; j < SPAWN_PREDICTION_LIMIT; ++j)
		if (result->best[j].probability <= cutoff) result->best[j].probability = 0;
}

void spawn_predictions_clear(void)
{
	spawn_body_count = 0;
}

void spawn_predictions_update(unsigned flags)
{
	static struct spawn_candidate starts[MAXIMUM_OBJECT_NAMES_PER_SCENARIO];
	struct data_iterator iterator;
	struct player_datum *player;
	struct scenario *scenario;
	short i, j, count = 0, bodies = 0;
	short teams[2] = {0, 0}, living[2] = {0, 0};
	spawn_predictions_clear();
	if (!(flags & PERFORMANCE_SPAWN_FLAGS) || !game_engine_running() ||
		game_engine->type != game_engine_slayer || !game_engine_has_teams() ||
		game_engine_showing_postgame()) return;
	data_iterator_new(&iterator, player_data);
	while ((player = (struct player_datum *)data_iterator_next(&iterator)) != NULL)
	{
		struct spawn_body *body;
		if (player->quit_out_of_game) continue;
		if (!VALID_INDEX(player->team_index, 2) || ++teams[player->team_index] > 2) return;
		body = &spawn_bodies[bodies++];
		body->player = iterator.datum_index;
		body->team = player->team_index;
		body->alive = player->unit_index != NONE;
		if (body->alive)
		{
			++living[body->team];
			object_get_origin(player->unit_index, &body->origin);
		}
	}
	if (bodies != 1 && bodies != 4) return;
	scenario = global_scenario_get();
	for (i = 0; i < scenario->players.count; ++i)
	{
		struct player_starting_location const *start = TAG_BLOCK_GET_ELEMENT(
			&scenario->players, i, struct player_starting_location);
		if (!match_game_type(game_engine_slayer, 4, start->game_types) || nearby_vehicle(start)) continue;
		if (count == NUMBEROF(starts)) return;
		starts[count].position = start->position;
		starts[count].probability = 0;
		for (j = 0; j < bodies; ++j)
			if (spawn_bodies[j].alive)
				starts[count].distances[j] = distance3d(&spawn_bodies[j].origin, &start->position);
		++count;
	}
	if (!count) return;
	spawn_body_count = bodies;
	for (i = 0; i < bodies; ++i)
	{
		struct spawn_body *viewer = &spawn_bodies[i];
		short team = (short)viewer->team, mate = NONE;
		if (!viewer->alive) continue;
		for (j = 0; j < bodies; ++j)
			if (j != i && spawn_bodies[j].team == team) mate = j;
		/* Solo supplies a virtual teammate. A real teammate is omitted
		 * whether already dead or still standing beside the viewer. */
		spawn_add_distribution(starts, count, team, mate, 1);
		spawn_rank(&viewer->ally, starts, count, i);
	}
	if (bodies == 4)
		for (i = 0; i < 2; ++i)
		{
			/* With two survivors either could die next. With one or none,
			 * the current bodies already describe the next respawn. */
			if (living[i] == 2)
			{
				for (j = 0; j < bodies; ++j)
					if (spawn_bodies[j].team == i)
						spawn_add_distribution(starts, count, i, j, 0.5);
			}
			else spawn_add_distribution(starts, count, i, NONE, 1);
			spawn_rank(&enemy_forecasts[i], starts, count, NONE);
		}
}

struct spawn_forecast const *spawn_predictions_get(long viewer, short team)
{
	short i;
	if (!VALID_INDEX(team, 2)) return NULL;
	for (i = 0; i < spawn_body_count; ++i)
		if (spawn_bodies[i].player == viewer && spawn_bodies[i].alive)
		{
			if (spawn_bodies[i].team == team) return &spawn_bodies[i].ally;
			if (spawn_body_count == 4) return &enemy_forecasts[team];
		}
	return NULL;
}
