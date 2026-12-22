#ifndef HALO_OG_FORGE_FLIGHT_H
#define HALO_OG_FORGE_FLIGHT_H

#include "math/real_math.h"

/* The Forge camera: where it is, where it looks, and which way is level. */
struct forge_flight
{
	real_point3d eye;
	real_euler_angles2d look;
	real_vector3d forward, left, up;
};

/* Turn the view by these angles. The horizon always stays level. */
void forge_look(struct forge_flight *flight, real yaw, real pitch);

#endif
