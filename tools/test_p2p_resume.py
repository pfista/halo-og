"""Internet play notices that the game was stopped, and starts its services again.

A suspended process (an iPhone app in the background) or a sleeping Mac leaves
the internet play thread's wait far longer than it asked for. Before, each
broker connection was then closed as a failure and tried again half a minute
later or more, and an offer could name a public address the router no longer
kept.

The check, the STUN reset and the broker retry rule come from production
`p2p.c` and `p2p_signal.c`; the clock and the sockets are stand-ins. This is
not a live test: brokers, STUN servers and a real suspend are not involved.
"""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from tools.test_network_pings import block

ROOT = Path(__file__).resolve().parents[1]
PORT = ROOT / "port/linux/src"
COMPILER = shutil.which("clang") or shutil.which("cc")

THREAD = r'''
#include <assert.h>
#include <string.h>
#include "p2p_internal.h"
/* CONSTANTS */
/* STUN_SERVER */
static struct { struct stun_server stun[MAXIMUM_STUN_SERVERS]; int stun_count; } p2p;
static unsigned long now = 100000;
static int reconnects, logged;
unsigned long p2p_now(void) { return now; }
void p2p_signal_reconnect(void) { reconnects++; }
void platform_log(const char *format, ...) { (void)format; logged++; }
/* FUNCTIONS */
static void answered(void) {
    p2p.stun_count = 2;
    for (int index = 0; index < p2p.stun_count; index++) { p2p.stun[index].has_mapped = 1; p2p.stun[index].attempts = 1; }
}
int main(void) {
    int wait = LOOP_INTERVAL * 5;
    unsigned long waited;

    /* A wait of its own length, and one a slow machine stretched, change nothing. */
    answered(); waited = now; now += (unsigned long)wait;
    assert(!network_resumed(waited, wait) && stun_settled() && !reconnects && !logged);
    waited = now; now += (unsigned long)wait + PEER_TIMEOUT - 1;
    assert(!network_resumed(waited, wait) && p2p.stun[0].has_mapped && !reconnects);
    /* Stopped for longer than a peer lasts: the public address is asked again before an offer names it. */
    waited = now; now += (unsigned long)wait + PEER_TIMEOUT;
    assert(network_resumed(waited, wait) && reconnects == 1 && logged == 1);
    assert(!stun_settled() && !p2p.stun[0].has_mapped && !p2p.stun[1].has_mapped && !p2p.stun[0].attempts);
    /* A server that had given up answering is asked again too. */
    answered(); p2p.stun[1].has_mapped = 0; p2p.stun[1].attempts = STUN_ATTEMPTS;
    waited = now; now += 300000;
    assert(network_resumed(waited, wait) && reconnects == 2 && !p2p.stun[1].attempts);
    /* The next wait is ordinary again. */
    waited = now; now += (unsigned long)wait;
    assert(!network_resumed(waited, wait) && reconnects == 2);
    return 0;
}
'''

BROKERS = r'''
#include <assert.h>
#include <string.h>
#include "p2p_internal.h"
/* CONSTANTS */
/* STATES */
/* BROKER */
static struct {
    struct broker brokers[MAXIMUM_BROKERS];
    int broker_count, joining, join_answered;
    unsigned long join_nonce_time, join_sent_time;
    unsigned char join_nonce[NONCE_SIZE];
} signalling;
static unsigned long now = 100000;
static int connects, closed_sockets;
unsigned long p2p_now(void) { return now; }
static int posix_socket_close(int socket) { (void)socket; closed_sockets++; return 0; }
static void posix_random_bytes(void *bytes, unsigned long size) { memset(bytes, 0, size); }
static void broker_connect(struct broker *broker) {
    connects++; broker->socket = 7; broker->state = _broker_connecting; broker->state_time = p2p_now();
}
static void broker_connected(struct broker *broker) { (void)broker; }
static void broker_flush(struct broker *broker) { (void)broker; }
static void broker_readable(struct broker *broker) { (void)broker; }
static void broker_send(struct broker *broker, unsigned char type, const unsigned char *body, int size) {
    (void)type; (void)body; (void)size; broker->sent_time = p2p_now();
}
static void send_join(void) { }
static int list_holds(const int *list, int count, int socket) { (void)list; (void)count; (void)socket; return 0; }
/* FUNCTIONS */
/* a broker connected and heard from, as the game was stopped */
static void connected(void) {
    memset(&signalling, 0, sizeof(signalling)); connects = closed_sockets = 0;
    signalling.broker_count = 2;
    for (int index = 0; index < 2; index++) {
        struct broker *broker = &signalling.brokers[index];
        broker->socket = 5 + index; broker->state = _broker_ready;
        broker->state_time = broker->sent_time = broker->heard_time = now;
    }
}
int main(void) {
    /* Stopped for five minutes, nothing done: each connection is found silent, counted a failure, and waits. */
    connected(); now += 300000;
    p2p_signal_update(NULL, 0, NULL, 0);
    assert(closed_sockets == 2 && !connects && signalling.brokers[0].failures == 1);
    now += 2 * RETRY_INTERVAL - 1; p2p_signal_update(NULL, 0, NULL, 0);
    assert(!connects);
    now += 1; p2p_signal_update(NULL, 0, NULL, 0);
    assert(connects == 2);
    /* Told the game was stopped: closed without a failure, and connecting on the next pass. */
    connected(); signalling.brokers[1].failures = 3; now += 300000;
    p2p_signal_reconnect();
    assert(closed_sockets == 2 && signalling.brokers[0].state == _broker_idle && signalling.brokers[0].socket < 0);
    assert(!signalling.brokers[0].failures && !signalling.brokers[1].failures);
    p2p_signal_update(NULL, 0, NULL, 0);
    assert(connects == 2 && signalling.brokers[0].state == _broker_connecting);
    /* One waiting out its failures is tried at once; one not yet tried keeps its own time. */
    connected();
    signalling.brokers[0].socket = -1; signalling.brokers[0].state = _broker_idle; signalling.brokers[0].failures = 4;
    signalling.brokers[1].socket = -1; signalling.brokers[1].state = _broker_idle; signalling.brokers[1].state_time = now;
    p2p_signal_reconnect(); p2p_signal_update(NULL, 0, NULL, 0);
    assert(connects == 1 && signalling.brokers[0].state == _broker_connecting && signalling.brokers[1].state == _broker_idle);
    assert(!closed_sockets);
    return 0;
}
'''


def build(text, name, folder):
    path = Path(folder) / f"{name}.c"
    path.write_text(text)
    executable = path.with_suffix("")
    compiled = subprocess.run([COMPILER, "-std=gnu11", "-O1", "-g", "-Wall", "-Wextra", "-Werror",
                               "-Wno-unused-function", "-fsanitize=address,undefined",
                               "-fno-sanitize-recover=undefined", f"-I{PORT}", f"-I{ROOT / 'port/linux/include'}",
                               str(path), "-o", str(executable)], capture_output=True, text=True, timeout=120)
    if compiled.returncode:
        raise AssertionError(compiled.stderr)
    return executable


@unittest.skipUnless(COMPILER, "C compiler required")
class P2PResumeTests(unittest.TestCase):
    def run_fixture(self, text, name):
        with tempfile.TemporaryDirectory(prefix="halo-p2p-resume-") as folder:
            result = subprocess.run([str(build(text, name, folder))], capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_a_long_wait_asks_stun_again_and_a_normal_one_does_not(self):
        source = (PORT / "p2p.c").read_text()
        text = THREAD.replace("/* CONSTANTS */", block(source, "enum\n{\n\t/* the tunnel's version 2") + ";").replace(
            "/* STUN_SERVER */", block(source, "struct stun_server\n") + ";").replace(
            "/* FUNCTIONS */", "\n".join(block(source, signature) for signature in (
                "static int elapsed(", "static int stun_settled(", "static int network_resumed(")))
        self.run_fixture(text, "thread")

    def test_brokers_reconnect_at_once_and_without_a_failure(self):
        source = (PORT / "p2p_signal.c").read_text()
        text = BROKERS.replace("/* CONSTANTS */", block(source, "enum\n{\n\tMAXIMUM_BROKERS") + ";").replace(
            "/* STATES */", block(source, "enum\n{\n\t_broker_idle") + ";").replace(
            "/* BROKER */", block(source, "struct broker\n") + ";").replace(
            "/* FUNCTIONS */", "\n".join(block(source, signature) for signature in (
                "static int elapsed(", "static void broker_close(", "void p2p_signal_update(",
                "void p2p_signal_reconnect(")))
        self.run_fixture(text, "brokers")

    def test_without_the_reset_or_the_retry_the_fixtures_fail(self):
        """Negative controls: the public address kept, and a reconnect that still waits out a retry."""
        thread = (PORT / "p2p.c").read_text()
        kept = "\t\tp2p.stun[index].has_mapped = 0;\n"
        self.assertEqual(thread.count(kept), 1)
        thread = thread.replace(kept, "")
        text = THREAD.replace("/* CONSTANTS */", block(thread, "enum\n{\n\t/* the tunnel's version 2") + ";").replace(
            "/* STUN_SERVER */", block(thread, "struct stun_server\n") + ";").replace(
            "/* FUNCTIONS */", "\n".join(block(thread, signature) for signature in (
                "static int elapsed(", "static int stun_settled(", "static int network_resumed(")))
        brokers = (PORT / "p2p_signal.c").read_text()
        at_once = "\t\tbroker->state_time = p2p_now() - RETRY_INTERVAL;\n\t}\n}\n\nstatic void sync_all_topics("
        self.assertEqual(brokers.count(at_once), 1)
        brokers = brokers.replace(at_once, "\t}\n}\n\nstatic void sync_all_topics(")
        brokers_text = BROKERS.replace("/* CONSTANTS */", block(brokers, "enum\n{\n\tMAXIMUM_BROKERS") + ";").replace(
            "/* STATES */", block(brokers, "enum\n{\n\t_broker_idle") + ";").replace(
            "/* BROKER */", block(brokers, "struct broker\n") + ";").replace(
            "/* FUNCTIONS */", "\n".join(block(brokers, signature) for signature in (
                "static int elapsed(", "static void broker_close(", "void p2p_signal_update(",
                "void p2p_signal_reconnect(")))
        with tempfile.TemporaryDirectory(prefix="halo-p2p-resume-") as folder:
            for name, fixture_text in (("thread", text), ("brokers", brokers_text)):
                result = subprocess.run([str(build(fixture_text, name, folder))], capture_output=True, text=True, timeout=60)
                self.assertNotEqual(result.returncode, 0, name)

    def test_the_thread_checks_each_wait_and_drops_what_the_sockets_said(self):
        source = (PORT / "p2p.c").read_text()
        thread = block(source[source.index("static void *p2p_thread("):], "static void *p2p_thread(")
        select = thread.index("posix_socket_select(read, &read_count")
        check = thread.index("if (network_resumed(waited, wait))")
        # The time is taken just before the wait, and the check runs with the lock held, before any socket is read.
        self.assertLess(thread.index("waited = p2p_now();"), select)
        self.assertLess(select, thread.index("pthread_mutex_lock(&p2p_lock);", select))
        self.assertLess(thread.index("pthread_mutex_lock(&p2p_lock);", select), check)
        self.assertLess(check, thread.index("tunnel_readable();"))
        self.assertIn("read_count = write_count = 0;", thread[check:check + 80])


if __name__ == "__main__":
    unittest.main()
