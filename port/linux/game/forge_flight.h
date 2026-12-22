#ifndef HALO_OG_FORGE_FLIGHT_H
#define HALO_OG_FORGE_FLIGHT_H

#include "math/real_math.h"

/* The Forge camera: where it is, where it looks, and which way is level. */
struct forge_flight
{
	real_point3d eye;
	real_vector3d velocity;
	real_euler_angles2d look;
	real_vector3d forward, left, up;
};

/* What the camera asks of the map. */
struct forge_space
{
	int (*open)(real_point3d const *point);
	/* The first solid surface along the way: its normal, and how far along. */
	int (*wall)(real_point3d const *point, real_vector3d const *way, real_vector3d *normal, real *t);
};

/* Turn the view by these angles. The horizon always stays level. */
void forge_look(struct forge_flight *flight, real yaw, real pitch);
/* A stick reaches 1 on both axes when pushed into a corner, as in the game. */
void forge_stick(short raw_x, short raw_y, real *x, real *y);
/* Ahead and left follow the view, rise goes straight up, all from -1 to 1. */
void forge_fly(struct forge_flight *flight, real ahead, real left, real rise, real speed, real dt,
	struct forge_space const *space);
/* Tip a piece as seen from this heading: raise its far end, lean it right. */
void forge_tip(real heading, int raise, int lean, int turn, unsigned char *pitch, unsigned char *roll);

#endif
