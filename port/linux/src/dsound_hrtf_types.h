/* Adapted from OpenH1/OpenH1, revision 6750db5a6c9716857bd1e63d9ec188a20c49f1d3.
 * Copyright OpenH1 contributors; AGPL-3.0-or-later.
 * Provenance and hardware measurements: docs/reading/xbox_audio.md. */

#ifndef DSOUND_HRTF_TYPES_H
#define DSOUND_HRTF_TYPES_H
#define HRTF_FRAMES 64
#define HRTF_NEAR 0.25f
#define HRTF_BANDS 9
#define HRTF_AZIMUTHS 13
#define HRTF_ELEVATIONS 7
struct hrtf_parameters
{
	/* each ear's delay (frames; left, right), and its weights of the
	bands' low passes and of the sound itself (hrtf_process: each band at
	its level, HRTF_BANDS of them told apart by HRTF_BANDS - 1 low passes) */
	float delay[2];
	float weights[2][HRTF_BANDS];
	/* (each ear's level in each band, dB: for the log, not ramped) */
	float decibels[2][HRTF_BANDS];
	/* each ear's gain: the pan's in the middle (-3 dB), with the voice's
	distance and direct path, the head's filters doing the rest */
	float gain;
	/* the gains of the front pair of speakers and the back pair (on
	stereo 1 and 0; on 5.1 DirectSound's split, surround_split) */
	float pair[2];
};

#endif
