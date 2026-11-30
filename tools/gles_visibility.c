/* The OpenGL ES renderer's visibility tests against a GPU that runs behind
   the CPU. Commands are queued and run only when the CPU waits on a frame's
   fence, or (the other case) as soon as a frame is presented.

   A lens flare's count must be read without stopping for the GPU, and must
   be its own: the count of that result slot's test, from the frame the GPU
   last finished, with the number of the test it came from.

   under_test.inc is the visibility section of production d3d8_gl.c
   (test_visibility_queries.py). */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef unsigned GLuint, GLenum, GLbitfield, DWORD, UINT;
typedef intptr_t GLintptr, GLsizeiptr;
typedef int BOOL, HRESULT;
typedef uint64_t ULONGLONG;
#define WINAPI
#define TRUE 1
#define FALSE 0
#define S_OK 0
#define D3DERR_TESTINCOMPLETE 1
#define CHECK(condition, ...) \
	do \
	{ \
		if (!(condition)) \
		{ \
			fprintf(stderr, "%s:%d: check failed: %s: ", __FILE__, __LINE__, #condition); \
			fprintf(stderr, __VA_ARGS__); \
			fputc('\n', stderr); \
			exit(1); \
		} \
	} while (0)

enum { VISIBILITY_TEST_SLOTS = 4096, STREAM_BUFFER_RING = 3, VISIBILITY_ALL_SAMPLES = 1000000 };
enum
{
	VISIBILITY_QUERY = 1, GL_QUERY_RESULT, GL_QUERY_RESULT_AVAILABLE, GL_ATOMIC_COUNTER_BUFFER, GL_COPY_READ_BUFFER,
	GL_COPY_WRITE_BUFFER, GL_BUFFER_UPDATE_BARRIER_BIT
};
#include "config.inc"

static struct { BOOL atomic_counters; } xgpu_capabilities;
static struct
{
	BOOL gl_ready, visibility_test_active;
	GLuint queries[VISIBILITY_TEST_SLOTS + 1], active_query;
	BOOL query_pending[VISIBILITY_TEST_SLOTS];
	unsigned long buffer_ring;
	GLuint visibility_counters;
	unsigned long counter_next, counter_active;
	GLuint counter_snapshots[STREAM_BUFFER_RING];
	struct visibility_frame_test ring_tests[STREAM_BUFFER_RING][VISIBILITY_FRAME_TESTS];
	unsigned long ring_test_count[STREAM_BUFFER_RING];
	GLuint counter_values[VISIBILITY_TEST_SLOTS];
	GLuint visibility_latest[VISIBILITY_TEST_SLOTS];
	GLuint ring_queries[STREAM_BUFFER_RING][VISIBILITY_FRAME_TESTS];
	unsigned long long flare_tests_ended[LENS_FLARE_OCCLUSION_SLOT_COUNT];
	unsigned long long flare_tests_counted[LENS_FLARE_OCCLUSION_SLOT_COUNT];
} device;

/* ---------- the GPU */

enum { COUNTERS_BUFFER = 1, SNAPSHOT_BUFFER, QUERY_NAMES = VISIBILITY_TEST_SLOTS + 2 + STREAM_BUFFER_RING * VISIBILITY_FRAME_TESTS };
enum { _command_count, _command_query, _command_copy, _command_fence };

static struct command
{
	int kind;
	/* a counter and what its test's draws add, a query and its result, a snapshot, or a ring slot */
	unsigned long subject, amount;
} *commands;
static unsigned long commands_queued, commands_run, commands_capacity;

static GLuint counters[VISIBILITY_TEST_SLOTS];
static GLuint snapshots[STREAM_BUFFER_RING][VISIBILITY_TEST_SLOTS];
static GLuint query_results[QUERY_NAMES];
/* queued work that has not run: per query, per snapshot, and counter writes of any test */
static unsigned long query_unfinished[QUERY_NAMES], snapshot_unfinished[STREAM_BUFFER_RING];
static GLuint bound_read, bound_write, active_query;
static unsigned long next_samples;
/* a barrier has been issued since the last draw that counted */
static BOOL barrier;
/* the position after each ring slot's fence in the queue, 0 for none */
static unsigned long fence_position[STREAM_BUFFER_RING];
static unsigned long snapshot_reads, query_reads;
/* the GPU runs what is queued at each present, or only when it is waited for */
static BOOL gpu_keeps_up;

static void command_queue(int kind, unsigned long subject, unsigned long amount)
{
	if (commands_queued == commands_capacity)
	{
		commands_capacity = commands_capacity ? commands_capacity * 2 : 4096;
		commands = realloc(commands, commands_capacity * sizeof(*commands));
		CHECK(commands, "out of memory");
	}
	commands[commands_queued].kind = kind;
	commands[commands_queued].subject = subject;
	commands[commands_queued++].amount = amount;
}

static void gpu_run(unsigned long until)
{
	for (; commands_run < until; commands_run++)
	{
		const struct command *command = &commands[commands_run];

		switch (command->kind)
		{
		case _command_count:
			counters[command->subject] += (GLuint)command->amount;
			break;
		case _command_query:
			query_results[command->subject] = (GLuint)command->amount;
			query_unfinished[command->subject]--;
			break;
		case _command_copy:
			memcpy(snapshots[command->subject], counters, sizeof(counters));
			snapshot_unfinished[command->subject]--;
			break;
		}
	}
}

static void glBindBuffer(GLenum target, GLuint buffer)
{
	if (target == GL_COPY_READ_BUFFER)
		bound_read = buffer;
	else if (target == GL_COPY_WRITE_BUFFER)
		bound_write = buffer;
	else
		CHECK(target == GL_ATOMIC_COUNTER_BUFFER, "buffer target %u", target);
}

/* an unsynchronized write: it lands at once, whatever the GPU still has queued */
static void host_gl_buffer_write(unsigned int target, unsigned int offset, unsigned int size, const void *data)
{
	CHECK(target == GL_ATOMIC_COUNTER_BUFFER && size == sizeof(GLuint) && offset / sizeof(GLuint) < VISIBILITY_TEST_SLOTS,
		"a write that is not one counter's");
	memcpy(&counters[offset / sizeof(GLuint)], data, size);
}

static void glMemoryBarrier(GLbitfield barriers)
{
	CHECK(barriers == GL_BUFFER_UPDATE_BARRIER_BIT, "barrier %x", barriers);
	barrier = TRUE;
}

static void glCopyBufferSubData(GLenum read, GLenum write, GLintptr read_offset, GLintptr write_offset, GLsizeiptr size)
{
	CHECK(read == GL_COPY_READ_BUFFER && write == GL_COPY_WRITE_BUFFER && bound_read == COUNTERS_BUFFER &&
		bound_write >= SNAPSHOT_BUFFER && bound_write < SNAPSHOT_BUFFER + STREAM_BUFFER_RING && !read_offset &&
		!write_offset && size == (GLsizeiptr)sizeof(counters), "a copy that is not the counters into a snapshot");
	/* OpenGL ES 3.1 shows a copy the shaders' counter writes only after a barrier */
	CHECK(barrier, "the counters copied without a barrier since the draws that counted");
	snapshot_unfinished[bound_write - SNAPSHOT_BUFFER]++;
	command_queue(_command_copy, bound_write - SNAPSHOT_BUFFER, 0);
}

static void host_gl_fence_frame(unsigned int slot)
{
	CHECK(slot < STREAM_BUFFER_RING, "ring slot %u", slot);
	command_queue(_command_fence, slot, 0);
	fence_position[slot] = commands_queued;
}

/* the one place the CPU waits for the GPU: the stream buffers' ring has always waited here */
static void host_gl_wait_frame(unsigned int slot)
{
	CHECK(slot < STREAM_BUFFER_RING, "ring slot %u", slot);
	gpu_run(fence_position[slot]);
	fence_position[slot] = 0;
}

static void host_gl_read_buffer(unsigned int buffer, unsigned int offset, unsigned int size, void *data)
{
	CHECK(buffer >= SNAPSHOT_BUFFER && buffer < SNAPSHOT_BUFFER + STREAM_BUFFER_RING,
		"the counters themselves read: that waits for every draw that counts");
	CHECK(!snapshot_unfinished[buffer - SNAPSHOT_BUFFER], "a snapshot read before the GPU has made it: a wait");
	CHECK(!offset && size == sizeof(counters), "part of a snapshot read");
	memcpy(data, snapshots[buffer - SNAPSHOT_BUFFER], size);
	snapshot_reads++;
}

static void glBeginQuery(GLenum target, GLuint query)
{
	CHECK(target == VISIBILITY_QUERY && query && query < QUERY_NAMES && !active_query, "query %u begun", query);
	active_query = query;
}

static void glEndQuery(GLenum target)
{
	CHECK(target == VISIBILITY_QUERY && active_query, "no query to end");
	query_unfinished[active_query]++;
	command_queue(_command_query, active_query, next_samples ? 1 : 0);
	active_query = 0;
}

static void glGetQueryObjectuiv(GLuint query, GLenum name, GLuint *value)
{
	CHECK(query && query < QUERY_NAMES, "query %u read", query);
	if (name == GL_QUERY_RESULT_AVAILABLE)
	{
		*value = !query_unfinished[query];
		return;
	}
	CHECK(name == GL_QUERY_RESULT && !query_unfinished[query], "a query read before the GPU has finished it: a wait");
	*value = query_results[query];
	query_reads++;
}

#include "under_test.inc"

/* ---------- the game's side, and what it must be told */

enum { HISTORY = 64 };

/* per result slot: the tests of the latest frames that were listed (frame, count, the test's number in its slot) */
static struct slot_history
{
	unsigned long tests;
	struct { unsigned long frame, count; unsigned long long number; } listed[HISTORY];
} history[VISIBILITY_TEST_SLOTS];
static unsigned long frame, frame_tests;
static uint32_t random_state = 0x9e3779b9u;

static unsigned long random_below(unsigned long limit)
{
	random_state ^= random_state << 13;
	random_state ^= random_state >> 17;
	random_state ^= random_state << 5;
	return random_state % limit;
}

/* a visibility test: the game begins it, draws, and ends it in a result slot */
static void submit(unsigned long slot, unsigned long samples)
{
	struct slot_history *slot_history = &history[slot];
	unsigned long count = xgpu_capabilities.atomic_counters ? samples : samples ? VISIBILITY_ALL_SAMPLES : 0;

	next_samples = samples;
	D3DDevice_BeginVisibilityTest();
	if (xgpu_capabilities.atomic_counters)
	{
		/* (the draws' fragments count in the counter the renderer bound for them) */
		command_queue(_command_count, device.counter_active, samples);
		barrier = FALSE;
	}
	CHECK(D3DDevice_EndVisibilityTest((DWORD)slot) == S_OK, "the test did not end");
	slot_history->tests++;
	/* (a frame can list so many; a test past them is made and its count dropped) */
	if (frame_tests++ >= VISIBILITY_FRAME_TESTS)
		return;
	memmove(&slot_history->listed[1], &slot_history->listed[0], (HISTORY - 1) * sizeof(slot_history->listed[0]));
	slot_history->listed[0].frame = frame;
	slot_history->listed[0].count = count;
	slot_history->listed[0].number = slot_history->tests;
}

static void present(void)
{
	frame_ring_advance();
	if (gpu_keeps_up)
		gpu_run(commands_queued);
	frame++;
	frame_tests = 0;
}

/* What the game is told about a slot at the start of a frame: the count of
the slot's latest listed test from a frame the ring has let go of (two before
the one just presented), and that test's number. Never another slot's, never
a newer or an older test's, whether the GPU is quick or slow. */
static void check_slot(unsigned long slot)
{
	const struct slot_history *slot_history = &history[slot];
	unsigned long entry, wanted = 0;
	unsigned long long number = 0;
	UINT result = 123456;

	CHECK(D3DDevice_GetVisibilityTestResult((DWORD)slot, &result, NULL) == S_OK,
		"slot %lu: the game was told to wait", slot);
	for (entry = 0; entry < HISTORY; entry++)
	{
		if (slot_history->listed[entry].number && slot_history->listed[entry].frame + STREAM_BUFFER_RING <= frame)
		{
			wanted = slot_history->listed[entry].count;
			number = slot_history->listed[entry].number;
			break;
		}
	}
	CHECK(result == wanted, "slot %lu in frame %lu: told %u, its own count is %lu", slot, frame, result, wanted);
	if (slot < LENS_FLARE_OCCLUSION_SLOT_COUNT)
		CHECK(xgpu_visibility_test_counted(slot) == number && xgpu_visibility_tests_ended(slot) == slot_history->tests,
			"slot %lu in frame %lu: the count is said to be test %llu of %llu, it is %llu of %lu", slot, frame,
			xgpu_visibility_test_counted(slot), xgpu_visibility_tests_ended(slot), number, slot_history->tests);
}

/* the slots a case uses: flares', one past them (a flare without a slot), and the transparent geometry's */
static const unsigned long case_slots[] = { 0, 1, 2, 7, 300, 2047, 2048, VISIBILITY_TEST_SLOTS - 1 };
enum { CASE_SLOTS = sizeof(case_slots) / sizeof(case_slots[0]) };

static void check_slots(void)
{
	unsigned long index;

	for (index = 0; index < CASE_SLOTS; index++)
		check_slot(case_slots[index]);
}

static void run(BOOL atomic_counters, BOOL keeps_up)
{
	unsigned long round, index, test;

	xgpu_capabilities.atomic_counters = atomic_counters;
	gpu_keeps_up = keeps_up;
	device.gl_ready = TRUE;
	device.visibility_counters = COUNTERS_BUFFER;
	for (index = 0; index < STREAM_BUFFER_RING; index++)
		device.counter_snapshots[index] = SNAPSHOT_BUFFER + (GLuint)index;
	for (index = 0; index <= VISIBILITY_TEST_SLOTS; index++)
		device.queries[index] = (GLuint)index + 1;
	for (index = 0; index < STREAM_BUFFER_RING; index++)
		for (test = 0; test < VISIBILITY_FRAME_TESTS; test++)
			device.ring_queries[index][test] = VISIBILITY_TEST_SLOTS + 2 + (GLuint)(index * VISIBILITY_FRAME_TESTS + test);
	check_slots();
	for (round = 0; round < 600; round++)
	{
		/* a few flares, a frame of none, a level full of lights, or more than a frame can list */
		unsigned long tests = round % 97 == 96 ? VISIBILITY_FRAME_TESTS + 150 : round % 5 == 4 ? 1028 :
			round % 11 == 10 ? 0 : 1 + random_below(40);

		for (test = 0; test < tests; test++)
		{
			unsigned long slot = tests > 100 ? test % LENS_FLARE_OCCLUSION_SLOT_COUNT : case_slots[random_below(CASE_SLOTS)];

			submit(slot, tests > 100 ? 1 + (test * 7 + round) % 90 : random_below(3) ? 1 + random_below(500) : 0);
		}
		present();
		check_slots();
		if (tests > 100)
		{
			for (index = 0; index < 64; index++)
				check_slot(random_below(LENS_FLARE_OCCLUSION_SLOT_COUNT));
		}
	}
	/* every frame that listed a test was read once, from its snapshot or its queries, and never waited for */
	CHECK(atomic_counters ? snapshot_reads > 500 && !query_reads : query_reads > 100000 && !snapshot_reads,
		"%lu snapshots and %lu queries read", snapshot_reads, query_reads);
}

int main(int argc, char **argv)
{
	CHECK(argc == 3, "usage: gles_visibility counters|queries behind|keeping-up");
	run(!strcmp(argv[1], "counters"), !strcmp(argv[2], "keeping-up"));
	free(commands);
	return 0;
}
