/*
GUEST_MISC.C

Runtime support functions the guest's code generator (clang's Darwin
arm64_32 target) or the platform layer expect, which neither the game nor
musl provides.
*/

#include "guest_host.h"

#include <math.h>
#include <stdint.h>
#include <string.h>

typedef uint32_t __attribute__((aligned(1), may_alias)) guest_unaligned_u32;
typedef uint64_t __attribute__((aligned(1), may_alias)) guest_unaligned_u64;

/* Darwin's combined sine and cosine, which clang substitutes for
sin()/cos() pairs of the same argument */
struct guest_sincos_result { double sine, cosine; };
struct guest_sincosf_result { float sine, cosine; };

__attribute__((no_builtin)) struct guest_sincos_result __sincos_stret(double x)
{
	struct guest_sincos_result result;

	/* no_builtin: clang would turn sincos(), like a sin() and cos() pair,
	back into a call to this function */
	sincos(x, &result.sine, &result.cosine);
	return result;
}

__attribute__((no_builtin)) struct guest_sincosf_result __sincosf_stret(float x)
{
	struct guest_sincosf_result result;

	sincosf(x, &result.sine, &result.cosine);
	return result;
}

/* Darwin's exp10, which clang substitutes for pow(10, x) (so these must
not be written with pow, which would become calls to themselves) */
__attribute__((no_builtin)) float __exp10f(float x)
{
	return exp10f(x);
}

__attribute__((no_builtin)) double __exp10(double x)
{
	return exp10(x);
}

__attribute__((no_builtin)) void __bzero(void *buffer, size_t size)
{
	memset(buffer, 0, size);
}

/* no_builtin: the loop must not become a call to itself */
__attribute__((no_builtin)) void memset_pattern4(void *buffer, const void *pattern, size_t size)
{
	unsigned char *out = buffer;
	const unsigned char *pat = pattern;
	unsigned char tail[4];
	guest_unaligned_u32 p32;
	uint64_t p64;
	guest_unaligned_u32 *halves = (guest_unaligned_u32 *)&p64;
	size_t index;

	if (!size)
		return;
	p32 = *(const guest_unaligned_u32 *)pat;
	halves[0] = p32;
	halves[1] = p32;
	*(guest_unaligned_u32 *)tail = p32;
	while (size >= 8)
	{
		*(guest_unaligned_u64 *)out = p64;
		out += 8;
		size -= 8;
	}
	if (size >= 4)
	{
		*(guest_unaligned_u32 *)out = p32;
		out += 4;
		size -= 4;
	}
	for (index = 0; index < size; index++)
		out[index] = tail[index];
}

/* no_builtin: the loop must not become a call to itself */
__attribute__((no_builtin)) void memset_pattern8(void *buffer, const void *pattern, size_t size)
{
	unsigned char *out = buffer;
	const unsigned char *pat = pattern;
	unsigned char tail[8];
	guest_unaligned_u64 p64;
	size_t index;

	if (!size)
		return;
	p64 = *(const guest_unaligned_u64 *)pat;
	*(guest_unaligned_u64 *)tail = p64;
	while (size >= 8)
	{
		*(guest_unaligned_u64 *)out = p64;
		out += 8;
		size -= 8;
	}
	for (index = 0; index < size; index++)
		out[index] = tail[index];
}

/* no_builtin: the loop must not become a call to itself */
__attribute__((no_builtin)) void memset_pattern16(void *buffer, const void *pattern, size_t size)
{
	unsigned char *out = buffer;
	const unsigned char *pat = pattern;
	unsigned char tail[16];
	guest_unaligned_u64 lo, hi;
	size_t index;

	if (!size)
		return;
	lo = *(const guest_unaligned_u64 *)pat;
	hi = *(const guest_unaligned_u64 *)(pat + 8);
	*(guest_unaligned_u64 *)tail = lo;
	*(guest_unaligned_u64 *)(tail + 8) = hi;
	while (size >= 16)
	{
		*(guest_unaligned_u64 *)out = lo;
		*(guest_unaligned_u64 *)(out + 8) = hi;
		out += 16;
		size -= 16;
	}
	for (index = 0; index < size; index++)
		out[index] = tail[index];
}

void __stack_chk_fail(void)
{
	host_abort("stack smashing detected");
}

/* <execinfo.h>: the guest has no unwinder */
int backtrace(void **frames, int size)
{
	(void)frames;
	(void)size;
	return 0;
}

void backtrace_symbols_fd(void *const *frames, int size, int fd)
{
	(void)frames;
	(void)size;
	(void)fd;
}
