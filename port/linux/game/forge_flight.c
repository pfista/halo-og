/* How the Forge camera turns and flies, and how a held piece tips. Only
   arithmetic, so that a test can fly it (tools/test_forge_flight.py). */
#include "cseries.h"
#include "forge_flight.h"

#define CLEARANCE 0.1f /* from a surface, so that the view does not cut into it */

static real dot(real_vector3d const *a, real_vector3d const *b)
{
	return a->i * b->i + a->j * b->j + a->k * b->k;
}

static void add(real_vector3d *v, real_vector3d const *direction, real amount)
{
	v->i += direction->i * amount;
	v->j += direction->j * amount;
	v->k += direction->k * amount;
}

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

void forge_stick(short raw_x, short raw_y, real *x, real *y)
{
	real across = raw_x / 32767.f, along = raw_y / 32767.f;
	real most = (real)MAX(fabs(across), fabs(along));
	real scale = most > 0.f ? (real)sqrt(across * across + along * along) / most : 0.f;
	*x = MAX(-1.f, MIN(1.f, across * scale));
	*y = MAX(-1.f, MIN(1.f, along * scale));
}

void forge_fly(struct forge_flight *flight, real ahead, real left, real rise, real speed, real dt,
	struct forge_space const *space)
{
	real_vector3d wanted = {0.f, 0.f, 0.f}, step = {0.f, 0.f, 0.f}, way, normal;
	real_point3d next;
	/* A small push creeps, for placing things. A full one flies. */
	real push = (real)sqrt(ahead * ahead + left * left), along = MIN(1.f, push) * speed, length, t;
	int tries;
	add(&wanted, &flight->forward, ahead * along);
	add(&wanted, &flight->left, left * along);
	if (push > 1.f)
	{
		wanted.i /= push;
		wanted.j /= push;
		wanted.k /= push;
	}
	wanted.k += rise * speed;
	/* Ease into a new speed, the same at every frame rate. */
	add(&wanted, &flight->velocity, -1.f);
	add(&flight->velocity, &wanted, 1.f - (real)exp(-14.f * dt));
	if (dot(&flight->velocity, &flight->velocity) < 0.0001f) memset(&flight->velocity, 0, sizeof(flight->velocity));
	add(&step, &flight->velocity, dt);
	/* Slide along what is in the way, and stay a little clear of it. */
	for (tries = 0; tries < 4 && (length = (real)sqrt(dot(&step, &step))) > 0.f; tries++)
	{
		real into, room;
		way = step;
		/* far enough to see a surface that is met at a shallow angle */
		add(&way, &step, 8.f * CLEARANCE / length);
		if (!space->wall(&flight->eye, &way, &normal, &t)) break;
		if (dot(&step, &normal) > 0.f)
		{
			normal.i = -normal.i;
			normal.j = -normal.j;
			normal.k = -normal.k;
		}
		into = -dot(&step, &normal);
		room = MAX(0.f, -dot(&way, &normal) * t - CLEARANCE);
		if (into <= room) break;
		add(&step, &normal, into - room);
	}
	next.x = flight->eye.x + step.i;
	next.y = flight->eye.y + step.j;
	next.z = flight->eye.z + step.k;
	if (space->open(&next)) flight->eye = next;
	else memset(&flight->velocity, 0, sizeof(flight->velocity));
}

/* A layout's pitch and roll turn a piece about the map's own axes. Use the one
   that is nearest to across the view, so that "up" raises the far end from
   every side. */
static void raise_end(real heading, int amount, int turn, unsigned char *pitch, unsigned char *roll)
{
	real x = cosine(heading), y = sine(heading);
	unsigned char *angle = fabs(x) >= fabs(y) ? pitch : roll;
	if ((angle == pitch ? x : y) < 0.f) amount = -amount;
	*angle = (unsigned char)((*angle + amount + turn) % turn);
}

void forge_tip(real heading, int raise, int lean, int turn, unsigned char *pitch, unsigned char *roll)
{
	raise_end(heading, raise, turn, pitch, roll);
	raise_end(heading + 0.5f * _pi, lean, turn, pitch, roll);
}
