/* Adapted from OpenH1/OpenH1, revision 6750db5a6c9716857bd1e63d9ec188a20c49f1d3.
 * Copyright OpenH1 contributors; AGPL-3.0-or-later.
 * Provenance and hardware measurements: docs/reading/xbox_audio.md. */

/* ---------- reverb

The Xbox ran an I3DL2 reverb on its audio DSP (the effects image the game
downloads), fed by every 3D voice's I3DL2 mix bin. The game sets the listener
properties from the sound environment the camera is in (sound_dsound_xbox.c
dsound_set_listener_properties), and each 3D voice's room send from its
reverb attenuation and occlusion (dsound_channel_set_I3DL2_properties). This
is that DSP program's reverb, as decoded from the image and from the XDK
DirectSound's conversion of the listener properties into its parameters (in
every retail default.xbe), redone in floating point:
	- the send (here the mono bus, the room level and the Room HF low pass
	  already on it) is halved (and turned over at a Room HF of 0, as the
	  DSP's filter word did), and the reverb runs at half the output rate,
	  24 kHz: it takes every other frame and plays each of its frames twice,
	  as the DSP did (no filter either way: the reverberation stops at 12
	  kHz, with the images of the repeat above, and the send's top octave
	  is folded onto its bottom one, which is why a voice at the output's
	  rate sends its frames unfiltered, mix_voice);
	- every delay is a whole number of the DSP's 4-sample words, and the
	  input's delay line is REVERB_INPUT_SIZE long, a longer delay wrapping
	  round it as the DSP's did;
	- the reflections: on each of four channels (front left and right, back
	  left and right), the input the reflections delay after the sound, and
	  again a channel's share of the reverb delay after that, through a
	  feedback comb of a few milliseconds (gains -0.4, 0.4, -0.4, -0.4), at
	  the reflections level times a channel's weight (0.57, 0.52, 0.54,
	  0.6);
	- the late reverberation: a feedback delay network of four lines of
	  fixed lengths (58 to 103 ms) mixed by a Householder reflection, each
	  line decaying by 60 dB in the decay time (Jot: a gain of
	  10^(-3 length / (rate decay)), whole millibels), its high frequencies
	  in the decay time times the HF ratio at the HF reference (a one-pole
	  low pass; a ratio over 1 is held to 1, as the DSP's conversion does).
	  Into it go taps of the input the reflections and reverb delays after
	  the sound (and 2.4, 5.6 and 9.7 ms later), and the taps of a chain of
	  four delays (up to a second long, as the decay time and the density
	  make it, each decayed as the lines are), at 0.2 times the diffusion;
	  the chain's taps also go, at 1 minus the diffusion, round two loops as
	  long as the chain. Each channel hears a line, at the reverb level, and
	  a loop at half of it;
	- the four channels play from the front and back pairs on 5.1, and on
	  stereo each side's back channel at -3 dB with its front, as the
	  Xbox's stereo downmix (its encode processor's: left = front left +
	  0.707 center + 0.707 back left) played the back speakers' mix bins.
A change of environment crossfades each delay's read from its old length to
its new one, and each gain and filter, over REVERB_FADE_FRAMES: what is
reverberating carries on, without the click of a jump or the pitch shift of
a sliding delay (the DSP faded each tap out and in again, one by one). The
fade is short, 2 ms: recorded on an Xbox, a click played as the
environment was set, 2 ms into its sound, echoed as the new room alone, in
every environment (over 85 ms, as it was, its echo here was the room before's
for the most part, and 1 to 4 dB under the Xbox's, and the cave's, its
reverberation turned over, faded through nothing). The game moves the
environment a step each tick on the way to another (scenario.c), and each
step waits for the fade to the last to end (mix). audio.reverb = false fades
the reverb out over REVERB_LEVEL_FADE_FRAMES and stops it. Once
nothing has been sent for REVERB_QUIET_FRAMES and the reverberation is 120 dB
down, the reverb stops until something is sent again (outdoors, in the
menus). */

#define XBOX_REVERB_RATE (OUTPUT_RATE / 2)
#define XBOX_REVERB_INPUT_SIZE 6000 /* the input's and the chain's delays, a quarter of a second */
#define XBOX_REVERB_LOOP_SIZE 24000 /* the loops' */
#define XBOX_REVERB_CHANNELS 4
#define XBOX_REVERB_LINES 4
#define XBOX_REVERB_CHAIN 4
#define XBOX_REVERB_COMB_SIZE 720
#define XBOX_REVERB_FADE_FRAMES 96 /* 2 ms */
/* a new environment's delays wait 100 ms (REVERB_DELAY_HOLD_FRAMES): recorded
on an Xbox (the test bed's ninth run), a click played 2 or 25 ms after the
hallway gave way to the cave echoed at the cave's levels but at the
hallway's delays (its reflections from 7 ms, its late reverberation from
18), and one played 100 ms after it as in the cave alone (fitted: a hold of
4800 frames, the click trains' echoes within 4 to 7 dB rms of the
recordings', 15 before; 4200 to 5400 fit alike) */
#ifndef XBOX_REVERB_DELAY_HOLD_FRAMES
#define XBOX_REVERB_DELAY_HOLD_FRAMES 4800
#endif
#define XBOX_REVERB_LEVEL_FADE_FRAMES 4096 /* 85 ms */
/* the input's delay, the chain and a loop, played out */
#define XBOX_REVERB_QUIET_FRAMES (2 * (XBOX_REVERB_INPUT_SIZE * XBOX_REVERB_CHAIN + XBOX_REVERB_LOOP_SIZE))
#define XBOX_REVERB_QUIET_PEAK 1.0e-6f

/* each channel's reflections: its weight, its tap's part of the reverb
delay, and its comb's delay (a part of the reverb delay and seconds), gain
and line's length (its longest delay) */
static const float xbox_reverb_reflection_weights[XBOX_REVERB_CHANNELS] = { 0.57f, 0.52f, 0.54f, 0.6f };
static const float xbox_reverb_reflection_taps[XBOX_REVERB_CHANNELS] = { 0.1052f, 0.0673f, 0.1737f, 0.2404f };
static const float xbox_reverb_comb_parts[XBOX_REVERB_CHANNELS] = { 0.2469f, 0.2209f, 0.2311f, 0.2608f };
static const float xbox_reverb_comb_seconds[XBOX_REVERB_CHANNELS] = { 0.003651f, 0.003515f, 0.003673f, 0.003946f };
static const float xbox_reverb_comb_gains[XBOX_REVERB_CHANNELS] = { -0.4f, 0.4f, -0.4f, -0.4f };
static const long xbox_reverb_comb_sizes[XBOX_REVERB_CHANNELS] = { 680, 612, 640, 720 };
/* the lines' lengths (58, 70.3, 85.2 and 103.3 ms) */
static const long xbox_reverb_line_lengths[XBOX_REVERB_LINES] = { 1392, 1684, 2044, 2476 };
/* the taps of the input into the lines, after the reverb delay; which pair
of them goes into each line, with what signs (times the diffusion) */
static const long xbox_reverb_onset_taps[XBOX_REVERB_LINES] = { 0, 58, 134, 232 };
static const float xbox_reverb_onset_signs[2 * XBOX_REVERB_LINES] = { 1, -1, -1, 1, 1, 1, -1, -1 };
/* the chain's two taps on each of its delays, in parts of its length (the
second goes on into the next delay) */
static const float xbox_reverb_chain_taps[XBOX_REVERB_CHAIN][2] =
{
	{ 0.040023f, 0.021224f }, { 0.288186f, 0.37542f }, { 0.603764f, 0.623583f }, { 0.851905f, 0.759229f }
};

/* what an environment sets: delays in the reverb's samples (multiples of
4), gains, and the one-pole filters' coefficients (y = a y' + b x) */
struct xbox_reverb_filter
{
	float a, b;
};

struct xbox_reverb_parameters
{
	long reflections_delay, reflection_taps[XBOX_REVERB_CHANNELS], comb_delays[XBOX_REVERB_CHANNELS];
	long late_delay, chain[XBOX_REVERB_CHAIN][2], loop_length;
	float reflections_gains[XBOX_REVERB_CHANNELS], late_gain;
	float input_gain, onset_gains[2 * XBOX_REVERB_LINES], loop_input, network_input;
	struct xbox_reverb_filter lines[XBOX_REVERB_LINES], chain_filter, loop_filter;
};

static struct
{
	/* the bus of the current mix */

	/* the environment serial and properties of the parameters faded to */
	unsigned long serial;
	DSI3DL2LISTENER properties;
	/* the parameters fading from and to, and the frames of the fade left
	(none: from is to) */
	struct xbox_reverb_parameters from, to;
	unsigned long fade;
	/* the delays a change leaves in place (delays_from) for delay_hold
	frames before they cross to the new environment's over
	REVERB_FADE_FRAMES (delay_fade): the gains and filters are the new
	environment's at once (fade), its delays only after the hold */
	struct xbox_reverb_parameters delays_from;
	unsigned long delay_hold, delay_fade;
	/* the output's level, 1 while audio.reverb is on, moving to 0 when it
	is turned off; whether the buffers are silent; and the frames since the
	send or the output was last over REVERB_QUIET_PEAK */
	float level;
	BOOL silent;
	unsigned long quiet;

	/* whether the next output frame is the second of a reverb frame, and
	that frame's channels */
	BOOL odd;
	float held[XBOX_REVERB_CHANNELS];

	/* the delays, each written at position (of its size) */
	float input[XBOX_REVERB_INPUT_SIZE];
	float chain[XBOX_REVERB_CHAIN - 1][XBOX_REVERB_INPUT_SIZE];
	float combs[XBOX_REVERB_CHANNELS][XBOX_REVERB_COMB_SIZE];
	float lines[XBOX_REVERB_LINES][2476];
	float loops[2][XBOX_REVERB_LOOP_SIZE];
	unsigned long position;
	/* per-buffer ring indices maintained in lockstep with position % size */
	long input_pos, loop_pos;
	long comb_pos[XBOX_REVERB_CHANNELS];
	long line_pos[XBOX_REVERB_LINES];
	/* the filters' last outputs */
	float line_state[XBOX_REVERB_LINES], chain_state[XBOX_REVERB_CHAIN - 1], loop_state[2];
} xbox_reverb;



/* the DSP's: a float to a whole number, towards 0; a delay up to a whole
word, and down */
static long xbox_reverb_whole(double value)
{
	return (long)value;
}

static long xbox_reverb_word_up(long samples)
{
	return (samples + 1) & ~3L;
}

static long xbox_reverb_word_down(long samples)
{
	return samples & ~3L;
}

/* 10^(millibels / 2000), as the conversion works it out (in single
precision) */
static float xbox_reverb_gain(long millibels)
{
	return (float)pow(10.0, (double)((float)millibels * 0.0005f));
}

/* the one-pole filter whose gain is 10^(level / 2000) at low frequencies
and 10^((level + high) / 2000) at hertz, at the reverb's rate; levels at or
under -10000 silence it */
static struct xbox_reverb_filter xbox_reverb_filter_set(long level, long high, float hertz)
{
	struct xbox_reverb_filter filter = { 0.0f, 0.0f };
	double cosine, power, root;

	if (level <= DSBVOLUME_MIN)
		return filter;
	if (!high)
	{
		filter.b = level ? xbox_reverb_gain(level) : 1.0f;
		return filter;
	}
	cosine = cos(2.0 * 3.14159274 * hertz / XBOX_REVERB_RATE);
	power = xbox_reverb_gain(2 * high);
	root = sqrt(2.0 * power * (1.0 - cosine) - power * power * (1.0 - cosine * cosine));
	filter.a = (float)((1.0 - power * cosine - root) / (1.0 - power));
	filter.b = (1.0f - filter.a) * xbox_reverb_gain(level);
	/* under the DSP's least step, the filter passes nothing (whatever its a,
	which can come out at 1) */
	if (filter.b < 1.0f / 8388608.0f)
		filter.a = filter.b = 0.0f;
	return filter;
}

/* the filter of a delay of samples in the environment of properties: what
decays it 60 dB in the decay time, and its high frequencies in the decay
time times the HF ratio (held to 1) */
static struct xbox_reverb_filter xbox_reverb_decay_filter(long samples, const DSI3DL2LISTENER *properties)
{
	double loss = (double)samples * 4.16666662e-05f / properties->flDecayTime * -6000.0;
	long level = xbox_reverb_whole(loss);

	if (properties->flDecayHFRatio < 1.0f)
		loss /= properties->flDecayHFRatio;
	return xbox_reverb_filter_set(level, xbox_reverb_whole(loss) - level, properties->flHFReference);
}

/* the DSP's parameters of an environment, as DirectSound worked them out */
static void xbox_reverb_parameters_set(struct xbox_reverb_parameters *parameters, const DSI3DL2LISTENER *properties)
{
	float diffusion = properties->flDiffusion * 0.01f;
	/* how long the chain is: a second, shorter in a room of short decay
	(and more so as the density is less) */
	float length = (float)((2.0 - (double)0.01f * properties->flDensity) * 5.0 * (properties->flDecayTime - 1.0));
	double scale;
	long xbox_reverb_delay, previous = 0, chain_length;
	int index;

	length = length < 1.0f ? 1.0f : length > 60.0f ? 60.0f : length;
	scale = length < 2.5f ? ((double)length - (double)0.8f) * (double)0.588235259f : 1.0;

	parameters->reflections_delay = xbox_reverb_word_down(xbox_reverb_whole(properties->flReflectionsDelay * 24000.0));
	xbox_reverb_delay = xbox_reverb_word_down(xbox_reverb_whole(properties->flReverbDelay * 24000.0));
	parameters->late_delay = xbox_reverb_delay + parameters->reflections_delay;
	for (index = 0; index < XBOX_REVERB_CHANNELS; index++)
	{
		long comb = xbox_reverb_word_up(xbox_reverb_whole(((double)properties->flReverbDelay * xbox_reverb_comb_parts[index] +
			xbox_reverb_comb_seconds[index]) * 24000.0));

		parameters->reflection_taps[index] = parameters->reflections_delay +
			xbox_reverb_word_up(xbox_reverb_whole((double)xbox_reverb_delay * xbox_reverb_reflection_taps[index]));
		parameters->comb_delays[index] = comb > xbox_reverb_comb_sizes[index] ? xbox_reverb_comb_sizes[index] : comb;
		parameters->reflections_gains[index] = properties->lReflections <= DSBVOLUME_MIN ? 0.0f :
			xbox_reverb_gain(properties->lReflections) * xbox_reverb_reflection_weights[index];
	}

	/* the chain: its taps at their parts of its length, each delay's
	measured from the last's second tap and squeezed into the delay */
	chain_length = xbox_reverb_word_down(xbox_reverb_whole(scale * 24000.0));
	for (index = 0; index < XBOX_REVERB_CHAIN; index++)
	{
		long first = xbox_reverb_word_down(xbox_reverb_whole(scale * xbox_reverb_chain_taps[index][0] * 24000.0));
		long second = xbox_reverb_word_down(xbox_reverb_whole(scale * xbox_reverb_chain_taps[index][1] * 24000.0));
		long span = (first > second ? first : second) - previous;

		if (span > XBOX_REVERB_INPUT_SIZE - 1)
		{
			double squeeze = (double)(XBOX_REVERB_INPUT_SIZE - 1) / span;

			parameters->chain[index][0] = xbox_reverb_word_up(xbox_reverb_whole((first - previous) * squeeze));
			parameters->chain[index][1] = xbox_reverb_word_up(xbox_reverb_whole((second - previous) * squeeze));
		}
		else
		{
			parameters->chain[index][0] = first - previous;
			parameters->chain[index][1] = second - previous;
		}
		previous = second;
	}
	parameters->loop_length = chain_length > XBOX_REVERB_LOOP_SIZE ? XBOX_REVERB_LOOP_SIZE : chain_length;
	parameters->chain_filter = xbox_reverb_decay_filter(chain_length >> 2, properties);
	parameters->loop_filter = xbox_reverb_decay_filter(chain_length, properties);
	for (index = 0; index < XBOX_REVERB_LINES; index++)
		parameters->lines[index] = xbox_reverb_decay_filter(xbox_reverb_line_lengths[index], properties);

	for (index = 0; index < 2 * XBOX_REVERB_LINES; index++)
		parameters->onset_gains[index] = clamp_real(xbox_reverb_onset_signs[index] * diffusion, -1.0f, 1.0f);
	parameters->loop_input = 1.0f - diffusion;
	parameters->network_input = 0.2f * diffusion;
	parameters->late_gain = properties->lReverb <= DSBVOLUME_MIN ? 0.0f : xbox_reverb_gain(properties->lReverb);
	/* the send halved; the DSP's Room HF filter, which the send's low pass
	is, passes it whole at a Room HF of 0 with a gain of 1, which its 24-bit
	word holds as -1: the reverberation upside down (the cave's) */
	parameters->input_gain = properties->lRoomHF ? 0.5f : -0.5f;
}

/* a new environment, faded to unless the reverb is silent. The game sets the
same one again several times a second in some places (Derelict), which
changes nothing */
static void xbox_reverb_update(const DSI3DL2LISTENER *properties, unsigned long serial)
{
	BOOL reflections_off, held;

	xbox_reverb.serial = serial;
	if (!xbox_reverb.silent && !memcmp(properties, &xbox_reverb.properties, sizeof(*properties)))
		return;
	reflections_off = xbox_reverb.properties.lReflections <= DSBVOLUME_MIN;
	xbox_reverb.properties = *properties;
	/* the delays in use held, unless a hold is running already: then they
	cross to whichever environment is the last when it ends (the game moves
	from one to another a step each tick, scenario_get_sound_environment) */
	held = xbox_reverb.delay_hold || xbox_reverb.delay_fade;
	if (!held)
	{
		xbox_reverb.delays_from = xbox_reverb.to;
		xbox_reverb.delay_hold = XBOX_REVERB_DELAY_HOLD_FRAMES;
		xbox_reverb.delay_fade = XBOX_REVERB_FADE_FRAMES;
	}
	xbox_reverb_parameters_set(&xbox_reverb.to, properties);
	/* (from a room with no reflections, Halo's outdoors, the reflections'
	delays are the new room's at once: recorded, the cave's first
	reflections came at its 15 ms while its late reverberation waited) */
	if (!held && reflections_off)
	{
		int index;

		xbox_reverb.delays_from.reflections_delay = xbox_reverb.to.reflections_delay;
		for (index = 0; index < XBOX_REVERB_CHANNELS; index++)
		{
			xbox_reverb.delays_from.reflection_taps[index] = xbox_reverb.to.reflection_taps[index];
			xbox_reverb.delays_from.comb_delays[index] = xbox_reverb.to.comb_delays[index];
		}
	}
	if (xbox_reverb.silent)
		xbox_reverb.from = xbox_reverb.to;
	xbox_reverb.fade = xbox_reverb.silent ? 0 : XBOX_REVERB_FADE_FRAMES;
}

static void xbox_reverb_sync_positions(void)
{
	int index;

	xbox_reverb.input_pos = (long)(xbox_reverb.position % XBOX_REVERB_INPUT_SIZE);
	xbox_reverb.loop_pos = (long)(xbox_reverb.position % XBOX_REVERB_LOOP_SIZE);
	for (index = 0; index < XBOX_REVERB_CHANNELS; index++)
		xbox_reverb.comb_pos[index] = (long)(xbox_reverb.position % (unsigned long)xbox_reverb_comb_sizes[index]);
	for (index = 0; index < XBOX_REVERB_LINES; index++)
		xbox_reverb.line_pos[index] = (long)(xbox_reverb.position % (unsigned long)xbox_reverb_line_lengths[index]);
}

static void xbox_reverb_clear(void)
{
	memset(xbox_reverb.input, 0, sizeof(xbox_reverb.input));
	memset(xbox_reverb.chain, 0, sizeof(xbox_reverb.chain));
	memset(xbox_reverb.combs, 0, sizeof(xbox_reverb.combs));
	memset(xbox_reverb.lines, 0, sizeof(xbox_reverb.lines));
	memset(xbox_reverb.loops, 0, sizeof(xbox_reverb.loops));
	memset(xbox_reverb.line_state, 0, sizeof(xbox_reverb.line_state));
	memset(xbox_reverb.chain_state, 0, sizeof(xbox_reverb.chain_state));
	memset(xbox_reverb.loop_state, 0, sizeof(xbox_reverb.loop_state));
	memset(xbox_reverb.held, 0, sizeof(xbox_reverb.held));
	xbox_reverb.odd = FALSE;
	xbox_reverb.from = xbox_reverb.to;
	xbox_reverb.fade = 0;
	xbox_reverb.silent = TRUE;
	xbox_reverb.quiet = 0;
	xbox_reverb_sync_positions();
}

static void xbox_reverb_initialize(void)
{
	xbox_reverb.silent = TRUE;
	xbox_reverb.level = reverb_enabled ? 1.0f : 0.0f;
	xbox_reverb_sync_positions();
	xbox_reverb_update(&environment, environment_serial);
	xbox_reverb.delays_from = xbox_reverb.to;
	xbox_reverb.delay_hold = xbox_reverb.delay_fade = 0;
}

/* the delays' hold and crossfade moved on frames (output frames) */
static void xbox_reverb_delays_step(unsigned long frames)
{
	unsigned long step;

	step = frames < xbox_reverb.delay_hold ? frames : xbox_reverb.delay_hold;
	xbox_reverb.delay_hold -= step;
	frames -= step;
	if (!xbox_reverb.delay_hold && xbox_reverb.delay_fade)
	{
		xbox_reverb.delay_fade = frames < xbox_reverb.delay_fade ? xbox_reverb.delay_fade - frames : 0;
		if (frames && !xbox_reverb.delay_fade)
			xbox_reverb.delays_from = xbox_reverb.to;
	}
}

static float xbox_reverb_blend(float from, float to, float fade)
{
	return from + (to - from) * fade;
}

/* the sample of a delay line size long that went in delay samples ago: as
the DSP's, a delay of a block (16 samples) or more, and one longer than the
line wrapping round it. Since (((delay - 16) % size) + 16) % size == delay % size
for all delay >= 16, exact branch/subtraction wraparound produces bit-identical
ring indices without per-tap integer division. */
static float xbox_reverb_tap_pos(const float *line, long size, long position, long delay)
{
	long index;

	if (delay < 16)
		delay = 16;
	if (delay >= size)
	{
		delay -= size;
		if (delay >= size)
			delay %= size;
	}
	index = position - delay;
	if (index < 0)
		index += size;
	return line[index];
}

#if defined(__GNUC__) || defined(__clang__)
__attribute__((unused))
#endif
static float xbox_reverb_tap(const float *line, long size, long delay)
{
	return xbox_reverb_tap_pos(line, size, (long)(xbox_reverb.position % (unsigned long)size), delay);
}

/* the tap crossfaded from the from delay to the to delay by fade (0 to 1) */
static float xbox_reverb_read_pos(const float *line, long size, long position, long from, long to, float fade)
{
	float sample = xbox_reverb_tap_pos(line, size, position, from);

	return from == to ? sample : sample + (xbox_reverb_tap_pos(line, size, position, to) - sample) * fade;
}

static void xbox_reverb_write_pos(float *line, long position, float value)
{
	line[position] = flush_denormal(value);
}

static float xbox_reverb_filter(struct xbox_reverb_filter from, struct xbox_reverb_filter to, float fade, float *state, float x)
{
	*state = flush_denormal(xbox_reverb_blend(from.a, to.a, fade) * *state + xbox_reverb_blend(from.b, to.b, fade) * x);
	return *state;
}

/* a frame of the reverb (at REVERB_RATE) of input, its four channels into
channels */
static void xbox_reverb_frame(float input, float fade, float *channels)
{
	const struct xbox_reverb_parameters *from = &xbox_reverb.from, *to = &xbox_reverb.to, *dfrom = &xbox_reverb.delays_from;
	/* (the delays' own crossfade: none while they are held) */
	float dfade = xbox_reverb.delay_hold ? 0.0f : 1.0f - (float)xbox_reverb.delay_fade / XBOX_REVERB_FADE_FRAMES;
	float onset[XBOX_REVERB_LINES], taps[XBOX_REVERB_LINES], chain[XBOX_REVERB_CHAIN][2], sums[2], loops[2];
	float reflections, network_input, loop_input, mean = 0.0f, late_gain;
	long input_pos = xbox_reverb.input_pos;
	long loop_pos = xbox_reverb.loop_pos;
	int index;

	/* the reflections: each channel's comb */
	reflections = xbox_reverb_read_pos(xbox_reverb.input, XBOX_REVERB_INPUT_SIZE, input_pos, dfrom->reflections_delay, to->reflections_delay, dfade);
	for (index = 0; index < XBOX_REVERB_CHANNELS; index++)
	{
		float value = reflections + xbox_reverb_read_pos(xbox_reverb.input, XBOX_REVERB_INPUT_SIZE, input_pos,
			dfrom->reflection_taps[index], to->reflection_taps[index], dfade) +
			xbox_reverb_comb_gains[index] * xbox_reverb_read_pos(xbox_reverb.combs[index], xbox_reverb_comb_sizes[index],
			xbox_reverb.comb_pos[index], dfrom->comb_delays[index], to->comb_delays[index], dfade);

		xbox_reverb_write_pos(xbox_reverb.combs[index], xbox_reverb.comb_pos[index], value);
		channels[index] = value * xbox_reverb_blend(from->reflections_gains[index], to->reflections_gains[index], fade);
	}

	/* the lines' ends, with the input's four onset taps reused across both pairs */
	for (index = 0; index < XBOX_REVERB_LINES; index++)
	{
		long tap = xbox_reverb_onset_taps[index];

		onset[index] = xbox_reverb_read_pos(xbox_reverb.input, XBOX_REVERB_INPUT_SIZE, input_pos, dfrom->late_delay + tap, to->late_delay + tap, dfade);
	}
	for (index = 0; index < XBOX_REVERB_LINES; index++)
	{
		int pair_base = (2 * index) & (XBOX_REVERB_LINES - 1);

		taps[index] = xbox_reverb.lines[index][xbox_reverb.line_pos[index]] +
			xbox_reverb_blend(from->onset_gains[2 * index], to->onset_gains[2 * index], fade) * onset[pair_base] +
			xbox_reverb_blend(from->onset_gains[2 * index + 1], to->onset_gains[2 * index + 1], fade) * onset[pair_base + 1];
		mean += 0.5f * taps[index];
	}

	/* the chain's taps, summed in two, round the loops and into the lines */
	for (index = 0; index < XBOX_REVERB_CHAIN; index++)
	{
		const float *line = index ? xbox_reverb.chain[index - 1] : xbox_reverb.input;

		chain[index][0] = xbox_reverb_read_pos(line, XBOX_REVERB_INPUT_SIZE, input_pos, dfrom->chain[index][0], to->chain[index][0], dfade);
		chain[index][1] = xbox_reverb_read_pos(line, XBOX_REVERB_INPUT_SIZE, input_pos, dfrom->chain[index][1], to->chain[index][1], dfade);
	}
	sums[0] = chain[0][1] + chain[1][0] + chain[2][0] + chain[3][1];
	sums[1] = chain[0][0] + chain[1][1] + chain[2][1] + chain[3][0];
	network_input = xbox_reverb_blend(from->network_input, to->network_input, fade) * (sums[0] + sums[1]);
	loop_input = xbox_reverb_blend(from->loop_input, to->loop_input, fade);
	for (index = 0; index < 2; index++)
	{
		loops[index] = loop_input * sums[index] +
			xbox_reverb_read_pos(xbox_reverb.loops[index], XBOX_REVERB_LOOP_SIZE, loop_pos, dfrom->loop_length, to->loop_length, dfade);
		xbox_reverb_write_pos(xbox_reverb.loops[index], loop_pos,
			xbox_reverb_filter(from->loop_filter, to->loop_filter, fade, &xbox_reverb.loop_state[index], loops[index]));
	}
	for (index = 0; index < XBOX_REVERB_CHAIN - 1; index++)
	{
		xbox_reverb_write_pos(xbox_reverb.chain[index], input_pos,
			xbox_reverb_filter(from->chain_filter, to->chain_filter, fade, &xbox_reverb.chain_state[index], chain[index][1]));
	}

	/* the network: a Householder reflection of the lines' ends, decayed */
	for (index = 0; index < XBOX_REVERB_LINES; index++)
	{
		xbox_reverb_write_pos(xbox_reverb.lines[index], xbox_reverb.line_pos[index],
			xbox_reverb_filter(from->lines[index], to->lines[index], fade, &xbox_reverb.line_state[index],
			taps[index] - mean + network_input));
	}
	xbox_reverb_write_pos(xbox_reverb.input, input_pos, input);
	xbox_reverb.position++;
	if (++xbox_reverb.input_pos == XBOX_REVERB_INPUT_SIZE)
		xbox_reverb.input_pos = 0;
	if (++xbox_reverb.loop_pos == XBOX_REVERB_LOOP_SIZE)
		xbox_reverb.loop_pos = 0;
	for (index = 0; index < XBOX_REVERB_CHANNELS; index++)
	{
		if (++xbox_reverb.comb_pos[index] == xbox_reverb_comb_sizes[index])
			xbox_reverb.comb_pos[index] = 0;
	}
	for (index = 0; index < XBOX_REVERB_LINES; index++)
	{
		if (++xbox_reverb.line_pos[index] == xbox_reverb_line_lengths[index])
			xbox_reverb.line_pos[index] = 0;
	}

	late_gain = xbox_reverb_blend(from->late_gain, to->late_gain, fade);
	for (index = 0; index < XBOX_REVERB_CHANNELS; index++)
		channels[index] += late_gain * (taps[index] + 0.5f * loops[index / 2]);
}

/* adds the reverberation of send to output, its level moving to
target_level */
static void xbox_reverb_process(const float *send, float *output, unsigned long frames, float target_level)
{
	float peak = 0.0f;
	unsigned long frame;

	xbox_reverb.silent = FALSE;
	for (frame = 0; frame < frames; frame++)
	{
		const float *held = xbox_reverb.held;
		float level = xbox_reverb.level;

		if (!xbox_reverb.odd)
		{
			float fade = 1.0f - (float)xbox_reverb.fade / XBOX_REVERB_FADE_FRAMES;

			xbox_reverb_frame(xbox_reverb_blend(xbox_reverb.from.input_gain, xbox_reverb.to.input_gain, fade) * send[frame], fade, xbox_reverb.held);
		}
		xbox_reverb.odd = !xbox_reverb.odd;
		if (output_channels == 6)
		{
			output[frame * 6] += held[0] * level;
			output[frame * 6 + 1] += held[1] * level;
			output[frame * 6 + 4] += held[2] * level;
			output[frame * 6 + 5] += held[3] * level;
		}
		else
		{
			output[frame * 2] += (held[0] + 0.70710678f * held[2]) * level;
			output[frame * 2 + 1] += (held[1] + 0.70710678f * held[3]) * level;
		}
		peak = fabsf(held[0]) > peak ? fabsf(held[0]) : peak;
		peak = fabsf(held[1]) > peak ? fabsf(held[1]) : peak;
		peak = fabsf(held[2]) > peak ? fabsf(held[2]) : peak;
		peak = fabsf(held[3]) > peak ? fabsf(held[3]) : peak;
		peak = fabsf(send[frame]) > peak ? fabsf(send[frame]) : peak;
		if (xbox_reverb.fade && !--xbox_reverb.fade)
			xbox_reverb.from = xbox_reverb.to;
		xbox_reverb_delays_step(1);
		xbox_reverb.level = clamp_real(target_level, xbox_reverb.level - 1.0f / XBOX_REVERB_LEVEL_FADE_FRAMES,
			xbox_reverb.level + 1.0f / XBOX_REVERB_LEVEL_FADE_FRAMES);
	}
	xbox_reverb.quiet = peak > XBOX_REVERB_QUIET_PEAK ? 0 : xbox_reverb.quiet + frames;
}

/* whether anything is sent to the reverb in send */
static BOOL xbox_reverb_sent(const float *send, unsigned long frames)
{
	unsigned long frame;

	for (frame = 0; frame < frames; frame++)
	{
		if (fabsf(send[frame]) > XBOX_REVERB_QUIET_PEAK)
			return TRUE;
	}
	return FALSE;
}
