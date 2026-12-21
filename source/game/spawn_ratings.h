/* Shared by the stock selector and the read-only Team Slayer forecast.
 * Keep the stock comparisons and the order of floating-point operations. */
#ifndef __SPAWN_RATINGS_H
#define __SPAWN_RATINGS_H

static inline real spawn_distance_rating(real rating, real distance, boolean teams, boolean enemy)
{
	if (!teams || enemy || !(distance > 0.25f))
	{
		if (distance < 0.25f)
			rating = 0.0f;
		else if (distance < 1.0f)
			rating *= 0.1f;

		if (enemy)
		{
			if (distance < 2.0f)
				rating = 0.0f;
			else if (!(distance > 5.0f))
				rating = (distance - 2.0f) * rating * 0.33333334f;
		}
	}
	return rating;
}

static inline real spawn_add_friendly(real rating, real distance)
{
	if (distance >= 1.0f && distance <= 6.0f)
		rating += (real)pow((double)(1.0f - (distance - 1.0f) * 0.2f), (double)0.6f);
	return rating;
}

static inline real spawn_friendly_multiplier(real rating)
{
	if (rating > 3.0f)
		rating = 3.0f;
	return rating * 3.0f + 1.0f;
}
#endif
