/* How the Forge camera turns. Only arithmetic, so that a test can fly it
   (tools/test_forge_flight.py). */
#include "cseries.h"
#include "forge_flight.h"

void forge_look(struct forge_flight *flight, real yaw, real pitch)
{
	real_vector3d *forward = &flight->forward, *left = &flight->left;
	flight->look.yaw = (real)fmod(flight->look.yaw + yaw, 2.f * _pi);
	flight->look.pitch = MAX(-1.54f, MIN(1.54f, flight->look.pitch + pitch));
	/* Not matrix4x3_rotation_from_angles: it tilts about the map's Y axis, so
	   looking up from any heading but one rolls the view instead. */
	vector3d_from_euler_angles2d(forward, &flight->look);
	left->i = -sine(flight->look.yaw);
	left->j = cosine(flight->look.yaw);
	left->k = 0.f;
	flight->up.i = forward->j * left->k - forward->k * left->j;
	flight->up.j = forward->k * left->i - forward->i * left->k;
	flight->up.k = forward->i * left->j - forward->j * left->i;
}
