"""Reliability and negative-control tests for P2P networking and game directory hardening.

Exercises production C/Objective-C functions compiled with ASan+UBSan (on POSIX)
without external network dependencies:
- Async DNS resolution off p2p_thread (non-blocking during stalled lookups,
  no head-of-line blocking, cache hit/invalidation, plus sync negative control).
- 1024-bit tunnel anti-replay window (reordered KCP bursts, word boundaries,
  duplicate rejection, plus 64-bit negative control).
- Immediate KCP flush after ikcp_send()/ikcp_input() and ikcp_check() sleep bound
  (plus negative control without immediate flush).
- STUN single-reply settlement, parallel MQTT start, and fast ECONNREFUSED
  detection in real posix_socket_select() on loopback.
- Invite regeneration on host exit and public->private transition.
- UPnP cached router invalidation on router/Wi-Fi switch and STUN stale mapping
  invalidation on send/refresh failure.
- xnet socket->port cache eliminating per-packet getsockname() syscalls.
- Malformed directory entry skipping and version filtering before truncating
  to 64 (with negative controls).
- Persistent NSURLSession reuse in HaloDirectoryHTTP.m on macOS.
"""
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from tools.test_discord_presence import function_source
from tools.test_network_pings import block


ROOT = Path(__file__).resolve().parents[1]
PORT = ROOT / "port/linux/src"
KCP = ROOT / "port/third_party/kcp"
COMPILER = shutil.which("clang") or shutil.which("cc")


def sanitizers():
    if sys.platform == "win32":
        return ["-D_CRT_SECURE_NO_WARNINGS"]
    return ["-fsanitize=address,undefined", "-fno-sanitize-recover=undefined"]


def compile_and_run(folder, name, source_text, extra_sources=(), extra_flags=(), timeout=20):
    path = Path(folder) / f"{name}.c"
    path.write_text(source_text, encoding="utf-8")
    exe = path.with_suffix(".exe" if sys.platform == "win32" else "")
    cmd = [
        COMPILER, "-std=gnu11", "-O1", "-g", "-Wall", "-Wextra", "-Werror",
        "-Wno-unused-function", "-Wno-unused-parameter",
        *sanitizers(), *extra_flags,
        f"-I{PORT}",
        str(path), *[str(s) for s in extra_sources], "-o", str(exe),
    ]
    compiled = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if compiled.returncode != 0:
        raise AssertionError(f"compile failed for {name}:\n{compiled.stdout}\n{compiled.stderr}")
    return subprocess.run([str(exe)], capture_output=True, text=True, timeout=timeout)


def extract_dns_block(source):
    start = source.index("#define P2P_RESOLVE_PENDING")
    end = source.index("void p2p_register_url_scheme(")
    return source[start:end]


@unittest.skipUnless(COMPILER, "C compiler required")
class P2PReliabilityTests(unittest.TestCase):
    @unittest.skipIf(sys.platform == "win32", "POSIX pthreads async DNS harness")
    def test_async_dns_never_blocks_and_avoids_head_of_line_stalls(self):
        source = (PORT / "p2p.c").read_text(encoding="utf-8")
        dns_code = extract_dns_block(source)
        elapsed_fn = block(source, "static int elapsed(")
        netlong_fn = "static unsigned long network_long(unsigned long value)" + function_source(source, "network_long")

        harness_template = r'''
#include <assert.h>
#include <pthread.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include "posix.h"

static pthread_mutex_t stub_lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t stub_cond = PTHREAD_COND_INITIALIZER;
static int slow_started, release_slow, fast_calls, slow_calls, fail_calls;
static unsigned long fake_now = 10000;

unsigned long p2p_now(void) { return __atomic_load_n(&fake_now, __ATOMIC_RELAXED); }

posix_ulong posix_resolve_ipv4(const char *host) {
    if (!strcmp(host, "slow.broker.invalid")) {
        pthread_mutex_lock(&stub_lock);
        slow_calls++;
        slow_started = 1;
        pthread_cond_broadcast(&stub_cond);
        while (!release_slow)
            pthread_cond_wait(&stub_cond, &stub_lock);
        pthread_mutex_unlock(&stub_lock);
        return 0x04030201u;
    }
    if (!strcmp(host, "fast.broker.invalid")) {
        __atomic_add_fetch(&fast_calls, 1, __ATOMIC_RELAXED);
        return 0x08070605u;
    }
    __atomic_add_fetch(&fail_calls, 1, __ATOMIC_RELAXED);
    return 0;
}

/* ELAPSED */
/* DNS_CODE */
/* NETLONG */

static unsigned long wait_until_resolved(const char *host) {
    for (int i = 0; i < 400; i++) {
        unsigned long addr = p2p_resolve(host);
        if (addr != P2P_RESOLVE_PENDING)
            return addr;
        struct timespec ts = {0, 2000000};
        nanosleep(&ts, NULL);
    }
    return P2P_RESOLVE_PENDING;
}

int main(void) {
    /* 1. Numeric IPv4 literals resolve instantaneously without worker/DNS calls. */
    assert(p2p_resolve("127.0.0.1") == network_long(0x7F000001UL));
    assert(fast_calls == 0 && slow_calls == 0 && fail_calls == 0);

    /* 2. Stalled DNS lookup returns P2P_RESOLVE_PENDING immediately (non-blocking!). */
    unsigned long slow = p2p_resolve("slow.broker.invalid");
    assert(slow == P2P_RESOLVE_PENDING);
    assert(dns_has_pending());

    /* Wait for worker 1 to block inside slow.broker.invalid. */
    pthread_mutex_lock(&stub_lock);
    while (!slow_started)
        pthread_cond_wait(&stub_cond, &stub_lock);
    pthread_mutex_unlock(&stub_lock);

    /* 3. While slow.broker.invalid is blocked, fast.broker.invalid resolves on another worker. */
    assert(p2p_resolve("fast.broker.invalid") == P2P_RESOLVE_PENDING);
    assert(wait_until_resolved("fast.broker.invalid") == 0x08070605u);
    /* Cached hit does not invoke posix_resolve_ipv4 again. */
    assert(p2p_resolve("fast.broker.invalid") == 0x08070605u);
    assert(__atomic_load_n(&fast_calls, __ATOMIC_RELAXED) == 1);

    /* Failed lookup returns 0 without blocking caller. */
    assert(p2p_resolve("missing.invalid") == P2P_RESOLVE_PENDING);
    assert(wait_until_resolved("missing.invalid") == 0);

    /* 4. Unblock slow lookup and confirm cached result arrives cleanly. */
    pthread_mutex_lock(&stub_lock);
    release_slow = 1;
    pthread_cond_broadcast(&stub_cond);
    pthread_mutex_unlock(&stub_lock);
    assert(wait_until_resolved("slow.broker.invalid") == 0x04030201u);

    /* 5. Cache invalidation forces fresh resolution on next call. */
    dns_invalidate_host("fast.broker.invalid");
    assert(p2p_resolve("fast.broker.invalid") == P2P_RESOLVE_PENDING);
    assert(wait_until_resolved("fast.broker.invalid") == 0x08070605u);
    assert(__atomic_load_n(&fast_calls, __ATOMIC_RELAXED) == 2);

    dns_invalidate_all();
    assert(p2p_resolve("fast.broker.invalid") == P2P_RESOLVE_PENDING);
    assert(wait_until_resolved("fast.broker.invalid") == 0x08070605u);
    assert(__atomic_load_n(&fast_calls, __ATOMIC_RELAXED) == 3);
    return 0;
}
'''
        with tempfile.TemporaryDirectory(prefix="halo-async-dns-") as folder:
            text = (harness_template
                    .replace("/* ELAPSED */", elapsed_fn)
                    .replace("/* DNS_CODE */", dns_code)
                    .replace("/* NETLONG */", netlong_fn))
            result = compile_and_run(folder, "async_dns", text, extra_flags=("-pthread",))
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

            # Negative control: synchronous p2p_resolve blocks on slow lookup and cannot
            # return P2P_RESOLVE_PENDING before release_slow is set.
            sync_dns = """
#define P2P_RESOLVE_PENDING 0xFFFFFFFFUL
static int dns_has_pending(void) { return 0; }
static void dns_invalidate_host(const char *h) { (void)h; }
static void dns_invalidate_all(void) {}
unsigned long p2p_resolve(const char *host) { return posix_resolve_ipv4(host); }
"""
            bad_text = (harness_template
                        .replace("/* ELAPSED */", elapsed_fn)
                        .replace("/* DNS_CODE */", sync_dns)
                        .replace("/* NETLONG */", netlong_fn)
                        .replace("while (!release_slow)", "if (!release_slow) return 0x04030201u; while (0)"))
            bad_result = compile_and_run(folder, "sync_dns_neg", bad_text, extra_flags=("-pthread",))
            self.assertNotEqual(bad_result.returncode, 0)

    def test_replay_window_1024_bits_and_negative_control(self):
        source = (PORT / "p2p.c").read_text(encoding="utf-8")
        constants = block(source, "enum\n{\n\t/* the tunnel's version 2") + ";"
        fresh_fn = block(source, "static int packet_fresh(")
        recv_fn = block(source, "static void packet_received(")

        def build_fixture(const_block):
            return f'''
#include <assert.h>
#include <string.h>
#include "p2p_internal.h"
{const_block}
struct peer {{
    unsigned long long receive_highest;
    unsigned long long receive_window[REPLAY_WINDOW_WORDS];
}};
{fresh_fn}
{recv_fn}
int main(void) {{
    struct peer p;
    memset(&p, 0, sizeof(p));
    p.receive_window[0] = 1ULL;
    assert(REPLAY_WINDOW >= 512);
    /* Counter 0 is always rejected. */
    assert(!packet_fresh(&p, 0));

    /* Burst of 256 KCP segments + datagrams arriving completely out of order. */
    assert(packet_fresh(&p, 300));
    packet_received(&p, 300);
    for (unsigned long long c = 1; c < 300; c++) {{
        assert(packet_fresh(&p, c));
        packet_received(&p, c);
        assert(!packet_fresh(&p, c));
    }}
    assert(!packet_fresh(&p, 300));

    /* Exercise every critical word/bit shift boundary (1, 63, 64, 65, 128, 511, 512, 1023, 1024). */
    const unsigned long long jumps[] = {{1, 63, 64, 65, 127, 128, 511, 512, 1023, 1024, 2500}};
    unsigned long long cur = 300;
    for (size_t i = 0; i < sizeof(jumps) / sizeof(*jumps); i++) {{
        unsigned long long prev = cur;
        cur += jumps[i];
        assert(packet_fresh(&p, cur));
        packet_received(&p, cur);
        assert(!packet_fresh(&p, cur));
        if (jumps[i] < REPLAY_WINDOW) {{
            assert(!packet_fresh(&p, prev));
            if (prev + 1 < cur) {{
                assert(packet_fresh(&p, prev + 1));
                packet_received(&p, prev + 1);
                assert(!packet_fresh(&p, prev + 1));
            }}
        }}
    }}

    /* Exact window edge check at REPLAY_WINDOW - 1 vs REPLAY_WINDOW. */
    memset(&p, 0, sizeof(p));
    p.receive_window[0] = 1ULL;
    packet_received(&p, 5000);
    assert(packet_fresh(&p, 5000 - (REPLAY_WINDOW - 1)));
    packet_received(&p, 5000 - (REPLAY_WINDOW - 1));
    assert(!packet_fresh(&p, 5000 - (REPLAY_WINDOW - 1)));
    assert(!packet_fresh(&p, 5000 - REPLAY_WINDOW));
    return 0;
}}
'''
        with tempfile.TemporaryDirectory(prefix="halo-replay-") as folder:
            ok = compile_and_run(folder, "replay_ok", build_fixture(constants))
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)

            # Negative control: reverting to 64-bit window (1 word) fails.
            narrow = constants.replace("REPLAY_WINDOW_WORDS = 16,", "REPLAY_WINDOW_WORDS = 1,")
            self.assertNotEqual(narrow, constants)
            bad = compile_and_run(folder, "replay_64_neg", build_fixture(narrow))
            self.assertNotEqual(bad.returncode, 0)

    def test_kcp_immediate_flush_and_ikcp_check_sleep_bound(self):
        source = (PORT / "p2p.c").read_text(encoding="utf-8")
        stream_struct = block(source, "struct stream\n") + ";"
        stream_new_fn = block(source, "static struct stream *stream_new(")
        stream_msg_fn = block(source, "static void stream_message(")
        stream_recv_fn = block(source, "static void stream_received(")
        stream_upd_fn = block(source, "static void stream_update(")

        def build_fixture(upd_source):
            return f'''
#include <assert.h>
#include <stddef.h>
#include <string.h>
#include "ikcp.h"
#include "p2p_internal.h"
enum {{
    MAXIMUM_STREAMS = 4,
    MAXIMUM_PEER_STREAMS = 4,
    MAXIMUM_PEER_OPENING_STREAMS = 2,
    STREAM_BUFFER_SIZE = 16384,
    STREAM_CHUNK_SIZE = 1024,
    STREAM_LINGER_TIME = 10000,
    KCP_MTU = 1200,
    LOOP_INTERVAL = 10,
    _stream_open = 'O',
    _stream_data = 'D',
    _stream_close = 'C',
    _stream_awaiting_open = 0,
    _stream_connecting = 1,
    _stream_open_state = 2,
}};
struct peer {{ int used; }};
{stream_struct}
static struct {{
    struct peer peers[2];
    struct stream streams[MAXIMUM_STREAMS];
    IUINT32 finished[16];
    int finished_next;
}} p2p;
static unsigned long fake_now = 1000;
static unsigned char wire_packets[16][1400];
static int wire_sizes[16], wire_peers[16], wire_count;
unsigned long p2p_now(void) {{ return fake_now; }}
static int elapsed(unsigned long since, unsigned long time) {{
    return !since || (unsigned int)(p2p_now() - since) >= (unsigned int)time;
}}
static int kcp_output(const char *buffer, int size, ikcpcb *kcp, void *user) {{
    struct stream *s = user; (void)kcp;
    assert(wire_count < 16 && size <= 1400);
    memcpy(wire_packets[wire_count], buffer, (size_t)size);
    wire_sizes[wire_count] = size;
    wire_peers[wire_count] = s->peer;
    wire_count++;
    return 0;
}}
static void stream_opened(struct stream *s, const unsigned char *d, int n) {{ (void)s; (void)d; (void)n; }}
static void stream_flush_pending(struct stream *s) {{ (void)s; }}
static void stream_local_closed(struct stream *s) {{ s->local_closed = 1; }}
static void stream_free(struct stream *s) {{ ikcp_release(s->kcp); s->used = 0; }}
{stream_new_fn}
{stream_msg_fn}
{stream_recv_fn}
{upd_source}
int main(void) {{
    struct stream *sender = stream_new(0, 42);
    struct stream *receiver = stream_new(1, 42);
    assert(sender && receiver);
    sender->state = _stream_open_state;
    receiver->state = _stream_open_state;
    receiver->socket = 99; /* keep data in pending */

    /* Advance 4ms (< LOOP_INTERVAL = 10ms) and send a hit report: must flush immediately! */
    fake_now = 1004;
    stream_message(sender, _stream_data, "HIT!", 4);
    stream_update(sender);
    assert(wire_count == 1);
    assert(wire_peers[0] == 0);

    /* ikcp_check must bound select() sleep to <= 6ms (ts_flush is 1010, now is 1004). */
    IUINT32 next = ikcp_check(sender->kcp, (IUINT32)fake_now);
    assert((int)(IINT32)(next - (IUINT32)fake_now) <= 6);

    /* Deliver to receiver at t=1004: must deliver data AND flush ACK immediately! */
    stream_received(&p2p.peers[1], wire_packets[0], wire_sizes[0]);
    stream_update(receiver);
    assert(receiver->pending_size == 4 && !memcmp(receiver->pending, "HIT!", 4));
    assert(wire_count == 2 && wire_peers[1] == 1);

    ikcp_release(sender->kcp);
    ikcp_release(receiver->kcp);
    return 0;
}}
'''
        with tempfile.TemporaryDirectory(prefix="halo-kcp-") as folder:
            ikcp_obj = Path(folder) / "ikcp.o"
            ikcp_flags = ["-fsanitize=address"] if sys.platform != "win32" else []
            ikcp_build = subprocess.run(
                [COMPILER, "-std=gnu11", "-O1", "-g", "-Wno-deprecated-declarations",
                 *ikcp_flags, f"-I{KCP}", "-c", str(KCP / "ikcp.c"), "-o", str(ikcp_obj)],
                capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(ikcp_build.returncode, 0, ikcp_build.stdout + ikcp_build.stderr)

            ok = compile_and_run(folder, "kcp_flush", build_fixture(stream_upd_fn),
                                 extra_sources=(ikcp_obj,), extra_flags=(f"-I{KCP}",))
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)

            # Negative control: without immediate ikcp_flush on kcp_dirty, packet waits until t=1010.
            bad_upd = stream_upd_fn.replace("if (stream->kcp_dirty)", "if (0 && stream->kcp_dirty)")
            self.assertNotEqual(bad_upd, stream_upd_fn)
            bad = compile_and_run(folder, "kcp_flush_neg", build_fixture(bad_upd),
                                  extra_sources=(ikcp_obj,), extra_flags=(f"-I{KCP}",))
            self.assertNotEqual(bad.returncode, 0)

    def test_stun_single_reply_settlement_and_parallel_mqtt_start(self):
        source = (PORT / "p2p.c").read_text(encoding="utf-8")
        constants = block(source, "enum\n{\n\t/* the tunnel's version 2") + ";"
        stun_struct = block(source, "struct stun_server\n") + ";"
        settled_fn = block(source, "static int stun_settled(")
        joining_fn = block(source, "static void update_joining(")
        elapsed_fn = block(source, "static int elapsed(")

        def build_fixture(settled_code):
            return f'''
#include <assert.h>
#include <string.h>
#include "p2p_internal.h"
{constants}
{stun_struct}
static struct {{
    struct stun_server stun[MAXIMUM_STUN_SERVERS];
    int stun_count, stun_started;
    int join_requested, joining;
    unsigned char join_host[P2P_IDENTIFIER_SIZE];
    unsigned char join_host_hash[P2P_KEY_HASH_SIZE];
    unsigned char join_token[P2P_TOKEN_SIZE];
    unsigned long join_time;
}} p2p;
static int signal_starts, signal_joins, signal_stops;
unsigned long p2p_now(void) {{ return 5000; }}
void platform_log(const char *f, ...) {{ (void)f; }}
void p2p_hex(const unsigned char *b, int n, char *t) {{ (void)b; (void)n; t[0] = 0; }}
void p2p_signal_start(void) {{ signal_starts++; }}
void p2p_signal_join(const unsigned char *h, const unsigned char *t) {{ (void)h; (void)t; signal_joins++; }}
void p2p_signal_stop_joining(void) {{ signal_stops++; }}
{elapsed_fn}
{settled_code}
{joining_fn}
int main(void) {{
    p2p.stun_count = 2;
    p2p.join_requested = 1;
    /* Before any STUN reply: MQTT must start in parallel, while JOIN waits. */
    update_joining();
    assert(p2p.stun_started == 1 && signal_starts == 1 && signal_joins == 0 && p2p.join_requested == 1);

    /* As soon as server 0 replies, join proceeds even while dead server 1 has attempts < STUN_ATTEMPTS. */
    p2p.stun[0].has_mapped = 1;
    p2p.stun[1].has_mapped = 0;
    p2p.stun[1].attempts = 1;
    assert(stun_settled() == 1);
    update_joining();
    assert(p2p.joining == 1 && signal_joins == 1);
    return 0;
}}
'''
        with tempfile.TemporaryDirectory(prefix="halo-stun-mqtt-") as folder:
            ok = compile_and_run(folder, "stun_mqtt", build_fixture(settled_fn))
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)

            # Negative control: waiting for all STUN servers blocks on dead server 1.
            old_settled = """
static int stun_settled(void) {
    for (int i = 0; i < p2p.stun_count; i++)
        if (!p2p.stun[i].has_mapped && p2p.stun[i].attempts < STUN_ATTEMPTS) return 0;
    return 1;
}
"""
            bad = compile_and_run(folder, "stun_mqtt_neg", build_fixture(old_settled))
            self.assertNotEqual(bad.returncode, 0)

    @unittest.skipIf(sys.platform == "win32", "POSIX posix_net.c loopback select test")
    def test_posix_select_detects_refused_connect_immediately_without_false_eof_error(self):
        harness = r'''
#include <arpa/inet.h>
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/socket.h>
#include <time.h>
#include "posix.h"

struct guest_addr {
    uint16_t family;
    uint16_t port;
    uint32_t addr;
    uint8_t pad[8];
};

static long long now_ms(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (long long)ts.tv_sec * 1000LL + ts.tv_nsec / 1000000LL;
}

int main(void) {
    /* 1. Create a guaranteed closed loopback port (bind ephemeral, then close). */
    int probe = posix_socket(AF_INET, SOCK_STREAM, 0);
    assert(probe >= 0);
    struct guest_addr closed = {.family = AF_INET, .addr = htonl(INADDR_LOOPBACK)};
    assert(posix_socket_bind(probe, &closed, sizeof(closed)) == 0);
    int len = sizeof(closed);
    assert(posix_socket_getsockname(probe, &closed, &len) == 0 && closed.port != 0);
    assert(posix_socket_close(probe) == 0);

    /* Non-blocking connect to closed port must fail fast via error set (not write set!). */
    int s = posix_socket(AF_INET, SOCK_STREAM, 0);
    assert(s >= 0 && posix_socket_set_nonblocking(s, 1) == 0);
    int cr = posix_socket_connect(s, &closed, sizeof(closed));
    if (cr < 0) {
        int rlist[1] = {s}, wlist[1] = {s}, elist[1] = {s};
        int rc = 1, wc = 1, ec = 1;
        long long t0 = now_ms();
        int ready = posix_socket_select(rlist, &rc, wlist, &wc, elist, &ec, 2, 0, 0);
        long long dt = now_ms() - t0;
        assert(dt < 500);
        assert(ready > 0);
        assert(wc == 0); /* Failed connect must NOT be reported writeable! */
        assert(ec == 1 && elist[0] == s);
    }
    posix_socket_close(s);

    /* 2. Connect to a live loopback listener: writeable=1, error=0. */
    int listener = posix_socket(AF_INET, SOCK_STREAM, 0);
    struct guest_addr live = {.family = AF_INET, .addr = htonl(INADDR_LOOPBACK)};
    assert(posix_socket_bind(listener, &live, sizeof(live)) == 0);
    len = sizeof(live);
    assert(posix_socket_getsockname(listener, &live, &len) == 0);
    assert(posix_socket_listen(listener, 4) == 0);

    int client = posix_socket(AF_INET, SOCK_STREAM, 0);
    assert(client >= 0 && posix_socket_set_nonblocking(client, 1) == 0);
    (void)posix_socket_connect(client, &live, sizeof(live));
    int wlist[1] = {client}, elist[1] = {client};
    int wc = 1, ec = 1;
    int ready = posix_socket_select(NULL, NULL, wlist, &wc, elist, &ec, 2, 0, 0);
    assert(ready > 0 && wc == 1 && wlist[0] == client && ec == 0);

    int accepted = posix_socket_accept(listener, NULL, NULL);
    assert(accepted >= 0);

    /* 3. Peer closes cleanly (EOF): readable=1, error=0 (Darwin POLLPRI+POLLHUP must not fire error). */
    posix_socket_close(accepted);
    int rlist[1] = {client};
    int rc = 1;
    elist[0] = client; ec = 1;
    ready = posix_socket_select(rlist, &rc, NULL, NULL, elist, &ec, 2, 0, 0);
    assert(ready > 0 && rc == 1 && rlist[0] == client && ec == 0);

    posix_socket_close(client);
    posix_socket_close(listener);
    return 0;
}
'''
        if sys.platform == "darwin":
            net_src = (ROOT / "port/macos/host/posix_net.c", ROOT / "port/macos/host/host_discord.c")
            flags = (f"-I{ROOT}",)
        else:
            net_src = (PORT / "posix_net.c",)
            flags = ()
        with tempfile.TemporaryDirectory(prefix="halo-posix-select-") as folder:
            result = compile_and_run(folder, "posix_select", harness, extra_sources=net_src, extra_flags=flags)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_invite_regenerates_on_host_exit_and_public_to_private_transition(self):
        source = (PORT / "p2p.c").read_text(encoding="utf-8")
        # Verify ENDPOINT_SWITCH_TIME is tightened to ~250ms.
        switch_match = re.search(r"\bENDPOINT_SWITCH_TIME\s*=\s*(\d+)", source)
        self.assertIsNotNone(switch_match)
        self.assertLessEqual(int(switch_match.group(1)), 500)

        hex_fn = block(source, "void p2p_hex(")
        hosting_fn = "static void update_hosting(void)" + function_source(source, "update_hosting")
        privacy_fn = "static void update_hosting_privacy(void)" + function_source(source, "update_hosting_privacy")
        harness = f'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "posix.h"
#include "p2p_internal.h"
static struct {{
    int hosting_socket, hosting, has_token, invite_copied, has_clipboard;
    int game_player_count, game_player_maximum, reported_player_count, reported_player_maximum, stun_started;
    unsigned char token[P2P_TOKEN_SIZE];
    char invite[P2P_LINK_SIZE];
    char clipboard[P2P_LINK_SIZE];
}} p2p;
static int public_games = 1, token_seq, signal_hosts, signal_stops;
static char last_dir_invite[P2P_LINK_SIZE], last_discord_secret[P2P_INVITE_CODE_SIZE + 1];
int config_boolean(const char *key) {{ assert(!strcmp(key, "network.public_games")); return public_games; }}
void platform_log(const char *f, ...) {{ (void)f; }}
void posix_random_bytes(void *buf, posix_ulong n) {{
    token_seq++;
    memset(buf, 0x10 + token_seq, (size_t)n);
}}
const unsigned char *p2p_public_key(void) {{ static unsigned char k[P2P_KEY_SIZE]; return k; }}
void p2p_key_hash(const unsigned char *k, unsigned char *h) {{ (void)k; memset(h, 0xaa, P2P_KEY_HASH_SIZE); }}
void game_directory_set_invite(const char *s) {{ snprintf(last_dir_invite, sizeof(last_dir_invite), "%s", s ? s : ""); }}
void p2p_signal_start(void) {{}}
void p2p_signal_host(const unsigned char *t) {{ (void)t; signal_hosts++; }}
void p2p_signal_stop_hosting(void) {{ signal_stops++; }}
static int connected_player_count(void) {{ return 0; }}
void p2p_discord_set_hosting(const char *s, int c, int m) {{
    (void)c; (void)m;
    snprintf(last_discord_secret, sizeof(last_discord_secret), "%s", s ? s : "");
}}
{hex_fn}
{hosting_fn}
{privacy_fn}
int main(void) {{
    char first_invite[P2P_LINK_SIZE], second_invite[P2P_LINK_SIZE], third_invite[P2P_LINK_SIZE];
    p2p.hosting_socket = 7;
    update_hosting_privacy(); update_hosting();
    strcpy(first_invite, p2p.invite);
    assert(token_seq == 1 && first_invite[0] && !strcmp(last_dir_invite, first_invite));
    /* Second pass observes public=1 while hosting. */
    update_hosting_privacy(); update_hosting();
    assert(token_seq == 1);

    /* Transition public -> private while still hosting: invite must rotate immediately! */
    public_games = 0;
    update_hosting_privacy(); update_hosting();
    strcpy(second_invite, p2p.invite);
    assert(token_seq == 2 && strcmp(first_invite, second_invite) != 0);
    assert(signal_stops == 1 && signal_hosts == 2);
    assert(!strcmp(last_discord_secret, second_invite + sizeof(P2P_INVITE_PREFIX) - 1));

    /* Leaving host mode clears token/invite so next hosted session gets a fresh invite! */
    p2p.hosting_socket = -1;
    update_hosting_privacy(); update_hosting();
    assert(!p2p.hosting && !p2p.has_token && !p2p.invite[0] && !last_dir_invite[0]);
    p2p.hosting_socket = 9;
    update_hosting_privacy(); update_hosting();
    strcpy(third_invite, p2p.invite);
    assert(token_seq == 3 && strcmp(second_invite, third_invite) != 0 && strcmp(first_invite, third_invite) != 0);
    return 0;
}}
'''
        with tempfile.TemporaryDirectory(prefix="halo-invite-rotate-") as folder:
            result = compile_and_run(folder, "invite_rotate", harness)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_upnp_router_invalidation_and_stun_refresh_invalidation(self):
        # 1. Production posix_upnp.c with fake miniupnpc backend simulating router switch.
        upnp_src = (PORT / "posix_upnp.c").read_text(encoding="utf-8")
        upnp_body = "\n".join(line for line in upnp_src.splitlines()
                              if not line.startswith('#include "miniupnpc.h"')
                              and not line.startswith('#include "upnpcommands.h"')
                              and not line.startswith('#include "upnperrors.h"'))
        upnp_harness = r'''
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define UPNPCOMMAND_SUCCESS 0
#define UPNP_CONNECTED_IGD 1
#define UPNP_PRIVATEIP_IGD 2
#define UPNP_DISCONNECTED_IGD 3
struct UPNPDev { int dummy; };
struct UPNPUrls { char *controlURL; };
struct IGDdatas { struct { char servicetype[32]; } first; };
static int router_generation = 1, fail_router_1 = 0, fail_add = 0, discover_calls = 0, free_calls = 0;
static struct UPNPDev dummy_dev;
static struct UPNPDev *upnpDiscover(int d, const char *i, const char *m, int s, int v6, unsigned char t, int *e) {
    (void)d; (void)i; (void)m; (void)s; (void)v6; (void)t; *e = 0;
    discover_calls++;
    return &dummy_dev;
}
static void freeUPNPDevlist(struct UPNPDev *dev) { (void)dev; }
static int UPNP_GetValidIGD(struct UPNPDev *dev, struct UPNPUrls *urls, struct IGDdatas *data,
                            char *lan, int lanlen, char *wan, int wanlen) {
    (void)dev; (void)wan; (void)wanlen;
    urls->controlURL = router_generation == 1 ? strdup("http://router1") : strdup("http://router2");
    strcpy(data->first.servicetype, "urn:test");
    snprintf(lan, (size_t)lanlen, "192.168.%d.20", router_generation);
    return UPNP_CONNECTED_IGD;
}
static void FreeUPNPUrls(struct UPNPUrls *urls) {
    free(urls->controlURL);
    urls->controlURL = NULL;
    free_calls++;
}
static int UPNP_GetGenericPortMappingEntry(const char *c, const char *s, const char *i, char *e,
    char *cl, char *ip, char *p, char *d, char *en, char *r, char *du) {
    (void)c; (void)s; (void)i; (void)e; (void)cl; (void)ip; (void)p; (void)d; (void)en; (void)r; (void)du;
    return 713;
}
static int UPNP_GetExternalIPAddress(const char *ctrl, const char *svc, char *out) {
    (void)svc;
    if (fail_router_1 && !strcmp(ctrl, "http://router1")) return -3;
    strcpy(out, !strcmp(ctrl, "http://router1") ? "203.0.113.1" : "203.0.113.2");
    return UPNPCOMMAND_SUCCESS;
}
static int UPNP_AddPortMapping(const char *ctrl, const char *svc, const char *ep, const char *ip,
    const char *lan, const char *desc, const char *proto, const char *rh, const char *lease) {
    (void)ctrl; (void)svc; (void)ep; (void)ip; (void)lan; (void)desc; (void)proto; (void)rh; (void)lease;
    return fail_add ? -3 : UPNPCOMMAND_SUCCESS;
}
static int UPNP_DeletePortMapping(const char *ctrl, const char *svc, const char *ep, const char *proto, const char *rh) {
    (void)ctrl; (void)svc; (void)ep; (void)proto; (void)rh;
    return UPNPCOMMAND_SUCCESS;
}
static const char *strupnperror(int err) { (void)err; return "err"; }
int posix_socket(int f, int t, int p) { (void)f; (void)t; (void)p; return -1; }
int posix_socket_bind(int s, const void *a, int l) { (void)s; (void)a; (void)l; return -1; }
int posix_socket_close(int s) { (void)s; return 0; }
void posix_random_bytes(void *b, unsigned int n) { memset(b, 1, n); }
''' + upnp_body + r'''
int main(void) {
    posix_ulong ext_addr = 0; unsigned short ext_port = 0; char err[128] = "";
    assert(posix_upnp_forward_udp(0x3412, 0x3412, &ext_addr, &ext_port, err, sizeof(err)) == 1);
    assert(discover_calls == 1 && free_calls == 0);
    assert(ext_addr == (203u | (0u << 8) | (113u << 16) | (1u << 24)));

    /* Simulate Wi-Fi switch to router 2: router 1 fails -> invalidates cache -> discovers router 2! */
    router_generation = 2; fail_router_1 = 1;
    assert(posix_upnp_forward_udp(0x3412, ext_port, &ext_addr, &ext_port, err, sizeof(err)) == 1);
    assert(discover_calls == 2 && free_calls == 1);
    assert(ext_addr == (203u | (0u << 8) | (113u << 16) | (2u << 24)));

    /* Add failure invalidates cache too so next attempt rediscovers cleanly. */
    fail_add = 1;
    assert(posix_upnp_forward_udp(0x3412, ext_port, &ext_addr, &ext_port, err, sizeof(err)) == 0);
    assert(!upnp.found && free_calls >= 2);
    return 0;
}
'''
        with tempfile.TemporaryDirectory(prefix="halo-upnp-") as folder:
            res = compile_and_run(folder, "upnp_inval", upnp_harness)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

        # 2. Production stun_send + stun_update invalidation on send error and refresh timeout.
        p2p_src = (PORT / "p2p.c").read_text(encoding="utf-8")
        constants = block(p2p_src, "enum\n{\n\t/* the tunnel's version 2") + ";"
        stun_struct = block(p2p_src, "struct stun_server\n") + ";"
        elapsed_fn = block(p2p_src, "static int elapsed(")
        stun_send_fn = block(p2p_src, "static int stun_send(")
        stun_upd_fn = block(p2p_src, "static void stun_update(")
        stun_harness = f'''
#include <assert.h>
#include <string.h>
#include "posix.h"
#include "p2p_internal.h"
#define P2P_RESOLVE_PENDING 0xFFFFFFFFUL
#define AF_INET 2
struct sockaddr_in {{ unsigned short sin_family, sin_port; struct {{ unsigned long s_addr; }} sin_addr; }};
{constants}
{stun_struct}
static struct {{
    int tunnel_socket, stun_count, stun_started;
    struct stun_server stun[MAXIMUM_STUN_SERVERS];
}} p2p;
static unsigned long fake_now = 10000;
static int send_fail = 0, dns_invalidations = 0, sends = 0;
unsigned long p2p_now(void) {{ return fake_now; }}
void platform_log(const char *f, ...) {{ (void)f; }}
void posix_random_bytes(void *b, posix_ulong n) {{ memset(b, 0x33, n); }}
static void make_address(struct sockaddr_in *a, unsigned long ip, unsigned short port) {{
    memset(a, 0, sizeof(*a)); a->sin_family = AF_INET; a->sin_addr.s_addr = ip; a->sin_port = port;
}}
static int would_block(void) {{ return 0; }}
static void dns_invalidate_host(const char *h) {{ (void)h; dns_invalidations++; }}
unsigned long p2p_resolve(const char *h) {{ (void)h; return P2P_RESOLVE_PENDING; }}
int posix_socket_sendto(int s, const void *b, int n, int f, const void *a, int al) {{
    (void)s; (void)b; (void)n; (void)f; (void)a; (void)al;
    sends++;
    return send_fail ? -1 : n;
}}
{elapsed_fn}
{stun_send_fn}
{stun_upd_fn}
int main(void) {{
    p2p.stun_started = 1; p2p.stun_count = 1;
    strcpy(p2p.stun[0].host, "stun.test");
    p2p.stun[0].address = 0x01020304u;
    p2p.stun[0].has_mapped = 1;
    p2p.stun[0].mapped_time = fake_now;

    /* 1. Refresh sends after STUN_REFRESH_INTERVAL and invalidates if all STUN_ATTEMPTS go unanswered. */
    fake_now += STUN_REFRESH_INTERVAL;
    for (int i = 0; i <= STUN_ATTEMPTS; i++) {{
        stun_update();
        fake_now += STUN_RETRY_INTERVAL;
    }}
    assert(!p2p.stun[0].has_mapped && !p2p.stun[0].address && dns_invalidations == 1);

    /* 2. Hard socket send error immediately invalidates mapping and cached IP. */
    p2p.stun[0].address = 0x05060708u;
    p2p.stun[0].has_mapped = 1;
    p2p.stun[0].mapped_time = fake_now;
    p2p.stun[0].refreshing = 0;
    p2p.stun[0].attempts = 0;
    send_fail = 1;
    fake_now += STUN_REFRESH_INTERVAL;
    stun_update();
    assert(!p2p.stun[0].has_mapped && !p2p.stun[0].address && dns_invalidations == 2);
    return 0;
}}
'''
        with tempfile.TemporaryDirectory(prefix="halo-stun-inval-") as folder:
            res = compile_and_run(folder, "stun_inval", stun_harness)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_xnet_socket_port_cache_eliminates_per_packet_getsockname(self):
        xnet_src = (PORT / "xnet.c").read_text(encoding="utf-8")
        cache_enum = block(xnet_src, "enum\n{\n\tMAXIMUM_BROADCAST_TARGETS") + ";"
        set_fn = block(xnet_src, "static void socket_port_cache_set(")
        clr_fn = block(xnet_src, "static void socket_port_cache_clear(")
        port_fn = "static unsigned short socket_port(SOCKET socket)" + function_source(xnet_src, "socket_port")
        harness = f'''
#include <assert.h>
#include <string.h>
#define AF_INET 2
typedef int SOCKET;
struct sockaddr_in {{ unsigned short sin_family, sin_port; struct {{ unsigned long s_addr; }} sin_addr; }};
{cache_enum}
static unsigned short cached_socket_ports[SOCKET_PORT_CACHE_SIZE];
static int getsockname_calls;
static unsigned short stub_ports[16];
int posix_socket_getsockname(int fd, void *addr, int *len) {{
    struct sockaddr_in *in = addr;
    getsockname_calls++;
    memset(in, 0, sizeof(*in));
    in->sin_family = AF_INET;
    in->sin_port = stub_ports[fd];
    *len = sizeof(*in);
    return 0;
}}
{set_fn}
{clr_fn}
{port_fn}
int main(void) {{
    stub_ports[5] = 0x1e14;
    assert(socket_port(5) == 0x1e14 && getsockname_calls == 1);
    /* 200 subsequent packet lookups hit cache with ZERO getsockname syscalls. */
    for (int i = 0; i < 200; i++)
        assert(socket_port(5) == 0x1e14);
    assert(getsockname_calls == 1);
    /* Closing clears the entry so a reused fd queries its new port freshly. */
    socket_port_cache_clear(5);
    stub_ports[5] = 0x2233;
    assert(socket_port(5) == 0x2233 && getsockname_calls == 2);
    assert(socket_port(5) == 0x2233 && getsockname_calls == 2);
    return 0;
}}
'''
        with tempfile.TemporaryDirectory(prefix="halo-xnet-cache-") as folder:
            res = compile_and_run(folder, "xnet_cache", harness)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_directory_malformed_skip_and_version_filter_negative_controls(self):
        proto_src = (PORT / "directory_protocol.c").read_text(encoding="utf-8")
        driver = r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "game_directory.h"
extern int halo_directory_parse_games_filtered(const char *json, int size,
    struct halo_directory_game *games, int capacity, int primary, int alternate);
int main(void) {
    static char buf[HALO_DIRECTORY_BODY_LIMIT];
    struct halo_directory_game out[HALO_DIRECTORY_MAX_GAMES];
    int pos = snprintf(buf, sizeof(buf), "{\"api_version\":1,\"server_time\":1000,\"games\":[");
    /* 70 incompatible entries + 1 malformed entry before 2 compatible entries. */
    for (int i = 0; i < 70; i++) {
        pos += snprintf(buf + pos, sizeof(buf) - (size_t)pos,
            "%s{\"id\":\"12345678-1234-1234-1234-%012d\",\"name\":\"Old %d\",\"map\":\"downrush\","
            "\"gametype\":\"Slayer\",\"invite\":\"halo-og://join/%064x\",\"player_count\":1,"
            "\"max_players\":16,\"network_version\":20006,\"expires_at\":1090,\"netcode\":\"distributed\"}",
            i ? "," : "", i, i, i + 1);
    }
    pos += snprintf(buf + pos, sizeof(buf) - (size_t)pos,
        ",{\"id\":\"bad\",\"map\":\"../stock\",\"invite\":\"https://evil.test/\"}");
    pos += snprintf(buf + pos, sizeof(buf) - (size_t)pos,
        ",{\"id\":\"12345678-1234-1234-1234-000000000101\",\"name\":\"LiveA\",\"map\":\"bloodgulch\","
        "\"gametype\":\"Slayer\",\"invite\":\"halo-og://join/%064x\",\"player_count\":2,"
        "\"max_players\":16,\"network_version\":20007,\"expires_at\":1090,\"netcode\":\"distributed\"}", 0xbb01);
    pos += snprintf(buf + pos, sizeof(buf) - (size_t)pos,
        ",{\"id\":\"12345678-1234-1234-1234-000000000102\",\"name\":\"LiveB\",\"map\":\"chillout\","
        "\"gametype\":\"CTF\",\"invite\":\"halo-og://join/%064x\",\"player_count\":4,"
        "\"max_players\":16,\"network_version\":%d,\"expires_at\":1090,\"netcode\":\"distributed\"}]}", 0xbb02, 0xCE27);
    int n = halo_directory_parse_games_filtered(buf, pos, out, HALO_DIRECTORY_MAX_GAMES, 20007, 0xCE27);
    assert(n == 2 && !strcmp(out[0].name, "LiveA") && !strcmp(out[1].name, "LiveB"));
    return 0;
}
'''
        with tempfile.TemporaryDirectory(prefix="halo-dir-neg-") as folder:
            ok = compile_and_run(folder, "dir_ok", driver, extra_sources=(PORT / "directory_protocol.c",))
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)

            # Negative control 1: returning -1 on malformed entry fails.
            bad_skip = Path(folder) / "bad_skip.c"
            mutated1 = proto_src.replace("if (!directory_skip(&j, 1)) return -1;", "return -1;")
            self.assertNotEqual(mutated1, proto_src)
            bad_skip.write_text(mutated1, encoding="utf-8")
            r1 = compile_and_run(folder, "dir_neg1", driver, extra_sources=(bad_skip,))
            self.assertNotEqual(r1.returncode, 0)

            # Negative control 2: truncating at 64 before checking version_ok drops LiveA/LiveB.
            bad_trunc = Path(folder) / "bad_trunc.c"
            mutated2 = proto_src.replace(
                "if (version_ok && live_ok && count < capacity) {",
                "if (scanned <= capacity && version_ok && live_ok && count < capacity) {",
            )
            self.assertNotEqual(mutated2, proto_src)
            bad_trunc.write_text(mutated2, encoding="utf-8")
            r2 = compile_and_run(folder, "dir_neg2", driver, extra_sources=(bad_trunc,))
            self.assertNotEqual(r2.returncode, 0)

    @unittest.skipUnless(sys.platform == "darwin", "Foundation NSURLSession reuse requires macOS")
    def test_macos_directory_http_reuses_persistent_nsurlsession(self):
        probe = r'''
#import <Foundation/Foundation.h>
#import <objc/runtime.h>
#include "game_directory.h"
#include <assert.h>
#include <string.h>

static int session_creations, requests_handled;

@interface ReuseFixtureProtocol : NSURLProtocol
@end
@implementation ReuseFixtureProtocol
+ (BOOL)canInitWithRequest:(NSURLRequest *)r { (void)r; return YES; }
+ (NSURLRequest *)canonicalRequestForRequest:(NSURLRequest *)r { return r; }
- (void)startLoading {
    requests_handled++;
    NSHTTPURLResponse *resp = [[NSHTTPURLResponse alloc] initWithURL:self.request.URL
        statusCode:200 HTTPVersion:@"HTTP/1.1" headerFields:@{@"Content-Length": @"2"}];
    [self.client URLProtocol:self didReceiveResponse:resp cacheStoragePolicy:NSURLCacheStorageNotAllowed];
    [self.client URLProtocol:self didLoadData:[@"{}" dataUsingEncoding:NSUTF8StringEncoding]];
    [self.client URLProtocolDidFinishLoading:self];
}
- (void)stopLoading {}
@end

@interface NSURLSessionConfiguration (ReuseFixture)
+ (NSURLSessionConfiguration *)reuseFixtureConfig;
@end
@implementation NSURLSessionConfiguration (ReuseFixture)
+ (NSURLSessionConfiguration *)reuseFixtureConfig {
    session_creations++;
    NSURLSessionConfiguration *cfg = [self reuseFixtureConfig];
    cfg.protocolClasses = @[ReuseFixtureProtocol.class];
    return cfg;
}
@end

int main(void) {
    @autoreleasepool {
        Method a = class_getClassMethod(NSURLSessionConfiguration.class, @selector(ephemeralSessionConfiguration));
        Method b = class_getClassMethod(NSURLSessionConfiguration.class, @selector(reuseFixtureConfig));
        method_exchangeImplementations(a, b);
        for (int i = 0; i < 5; i++) {
            char buf[32] = {0};
            int status = 0, retry = 0;
            int n = halo_directory_http("GET", "https://directory.fixture.invalid/v1/games",
                NULL, NULL, buf, sizeof(buf), &status, &retry);
            assert(n == 2 && status == 200 && !strcmp(buf, "{}"));
        }
        assert(requests_handled == 5);
        assert(session_creations == 1);
        method_exchangeImplementations(a, b);
    }
    return 0;
}
'''
        with tempfile.TemporaryDirectory(prefix="halo-nsurlsession-reuse-") as folder:
            src = Path(folder) / "reuse.m"
            exe = Path(folder) / "reuse"
            src.write_text(probe, encoding="utf-8")
            compiled = subprocess.run([
                "clang", "-fobjc-arc", "-fblocks", "-Wall", "-Wextra", "-Werror",
                "-Wno-unused-parameter", *sanitizers(),
                "-Iport/linux/src", str(src), "port/macos/native/HaloDirectoryHTTP.m",
                "-framework", "Foundation", "-o", str(exe),
            ], cwd=ROOT, capture_output=True, text=True, timeout=30)
            self.assertEqual(compiled.returncode, 0, compiled.stdout + compiled.stderr)
            res = subprocess.run([str(exe)], capture_output=True, text=True, timeout=30)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_local_candidates_include_tailscale_and_secondary_lan_within_four_slots(self):
        source = (PORT / "p2p.c").read_text(encoding="utf-8")
        fns = "\n".join((
            "static unsigned long network_long(unsigned long value)" + function_source(source, "network_long"),
            block(source, "static int append_unique_candidate("),
            block(source, "static int append_extra_interface_candidates("),
            block(source, "int p2p_local_candidates("),
        ))
        harness = f'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "posix.h"
#include "p2p_internal.h"

static struct {{
    unsigned short tunnel_port;
    int upnp_forwarded;
    struct p2p_candidate upnp_candidate;
    int stun_count;
    struct {{
        int has_mapped;
        struct p2p_candidate mapped;
    }} stun[4];
}} p2p;

static unsigned long mock_primary_lan;
static const char *mock_interfaces = "";

posix_ulong posix_local_ipv4_address(void) {{ return (posix_ulong)mock_primary_lan; }}
int posix_ipv4_interfaces_text(char *text, int size)
{{
    if (!mock_interfaces || !*mock_interfaces) {{
        if (size > 0) text[0] = 0;
        return 0;
    }}
    snprintf(text, (size_t)size, "%s", mock_interfaces);
    return 1;
}}

{fns}

static unsigned long ip(unsigned a, unsigned b, unsigned c, unsigned d)
{{
    return network_long((a << 24) | (b << 16) | (c << 8) | d);
}}

int main(void)
{{
    struct p2p_candidate out[P2P_MAXIMUM_CANDIDATES];
    int n;

    memset(&p2p, 0, sizeof(p2p));
    p2p.tunnel_port = 53125;
    mock_primary_lan = ip(192, 168, 4, 23);
    p2p.stun_count = 1;
    p2p.stun[0].has_mapped = 1;
    p2p.stun[0].mapped.address = ip(203, 0, 113, 7);
    p2p.stun[0].mapped.port = 53125;

    /* Primary LAN + STUN + Tailscale (100.64/10) + secondary LAN; skips down,
       169.254 link-local, loopback, and non-Tailscale p2p interfaces. */
    mock_interfaces =
        "en0 192.168.4.23, en5 169.254.10.2, utun9 10.99.0.2 (point to point), "
        "utun24 100.111.112.25 (point to point), en1 10.0.1.5, en2 10.0.2.9 (down)";
    n = p2p_local_candidates(out, P2P_MAXIMUM_CANDIDATES);
    assert(n == 4);
    assert(out[0].address == ip(192, 168, 4, 23));   /* primary LAN first */
    assert(out[1].address == ip(203, 0, 113, 7));    /* public STUN guaranteed */
    assert(out[2].address == ip(10, 0, 1, 5));       /* secondary broadcast LAN */
    assert(out[3].address == ip(100, 111, 112, 25)); /* Tailscale 100.64/10 */

    /* When there is no secondary LAN, Tailscale fills slot 2 cleanly. */
    mock_interfaces = "en0 192.168.4.23, utun24 100.111.112.25 (point to point)";
    n = p2p_local_candidates(out, P2P_MAXIMUM_CANDIDATES);
    assert(n == 3);
    assert(out[0].address == ip(192, 168, 4, 23));
    assert(out[1].address == ip(203, 0, 113, 7));
    assert(out[2].address == ip(100, 111, 112, 25));

    /* Never exceeds maximum_count even with many interfaces. */
    mock_interfaces =
        "en0 192.168.4.23, en1 10.0.1.5, en2 10.0.2.5, en3 10.0.3.5, "
        "utun24 100.111.112.25 (point to point)";
    n = p2p_local_candidates(out, P2P_MAXIMUM_CANDIDATES);
    assert(n == P2P_MAXIMUM_CANDIDATES);
    assert(out[0].address == ip(192, 168, 4, 23));
    assert(out[1].address == ip(203, 0, 113, 7));
    return 0;
}}
'''
        with tempfile.TemporaryDirectory(prefix="halo-local-candidates-") as folder:
            res = compile_and_run(folder, "local_candidates", harness)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)


if __name__ == "__main__":
    unittest.main()
