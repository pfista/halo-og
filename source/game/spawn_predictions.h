#ifndef __SPAWN_PREDICTIONS_H
#define __SPAWN_PREDICTIONS_H

enum { SPAWN_PREDICTION_LIMIT = 3 };
struct spawn_prediction
{
	real_point3d position;
	real probability;
};
struct spawn_forecast
{
	struct spawn_prediction best[SPAWN_PREDICTION_LIMIT];
	real nearby;
};

void spawn_predictions_update(unsigned flags);
void spawn_predictions_clear(void);
struct spawn_forecast const *spawn_predictions_get(long viewer, short team);
void hud_render_spawn_predictions(short local_player_index);

#endif
