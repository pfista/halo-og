"""A host tells a banned machine that it is kept out, not that the game is closed.

A machine in `bans.txt`, or dropped for cheating, that joined again was refused
with the code for a closed game, so its player read "game closed" and tried
again. The function that admits a machine and the code it leaves come from
production `network_server_manager.c`; the game list, the ban list and the
connection are stand-ins.
"""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from tools.test_network_pings import block

ROOT = Path(__file__).resolve().parents[1]
MANAGER = ROOT / "source/networking/network_server_manager.c"
HANDLER = ROOT / "source/networking/network_server_message_handler.c"
PROTOCOL = ROOT / "source/networking/network_game_protocol.h"

PREFIX = r'''
#include <assert.h>
#include <stddef.h>
#include <string.h>
typedef int boolean;
#define TRUE 1
#define FALSE 0
#define NONE (-1)
#define FLAG(bit) (1u<<(bit))
#define SET_FLAG(flags,bit,value) ((flags)=(value) ? ((flags)|FLAG(bit)) : ((flags)&~FLAG(bit)))
#define VALID_INDEX(index,count) ((index)>=0 && (index)<(count))
#define match_assert(file,line,expression) assert(expression)
#define NETWORK_SERVER_MANAGER_FILE ""
#define csmemcpy memcpy
#define IPV4_LOOPBACK_ADDRESS 0x0100007Fu
enum { MAXIMUM_NETWORK_MACHINE_COUNT = 4, MAXIMUM_KICKED_ADDRESSES = 4, _network_client_machine_validated_bit = 0 };
/* PROTOCOL */
struct transport_address { struct { unsigned long long_words[4]; } address; };
struct network_connection { unsigned long address; };
struct network_machine { boolean valid; char machine_index; };
struct network_game { struct network_machine machines[MAXIMUM_NETWORK_MACHINE_COUNT]; };
struct network_game_server_client_machine { struct network_connection *connection; unsigned flags; short machine_index; boolean local; };
struct network_game_server {
    struct network_game game;
    struct network_game_server_client_machine client_machines[MAXIMUM_NETWORK_MACHINE_COUNT];
};
static unsigned long network_game_server_kicked_addresses[MAXIMUM_KICKED_ADDRESSES];
static char network_game_server_hardware_ids[MAXIMUM_NETWORK_MACHINE_COUNT][33];
static boolean network_game_server_kick_pending[MAXIMUM_NETWORK_MACHINE_COUNT];
static unsigned long network_game_server_client_machine_addresses[MAXIMUM_NETWORK_MACHINE_COUNT];
static unsigned long network_game_server_client_machine_join_times[MAXIMUM_NETWORK_MACHINE_COUNT];
static unsigned long banned_address;
static void network_game_server_forget_datagram_endpoint(long machine) { (void)machine; }
static char const *banned_hardware_id = "";
static void network_event(char const *format, ...) { (void)format; }
static char const *transport_address_to_string(struct transport_address const *address) { (void)address; return ""; }
static void network_connection_get_address(struct network_connection *connection, struct transport_address *address, boolean local) {
    (void)local; address->address.long_words[0] = connection->address;
}
static boolean network_game_server_client_machine_is_local(struct network_game_server *server,
    struct network_game_server_client_machine *machine) { (void)server; return machine->local; }
static boolean network_distributed_banned(unsigned long address, char const *hardware_id) {
    return (banned_address && address == banned_address) || (*banned_hardware_id && !strcmp(hardware_id, banned_hardware_id));
}
static boolean network_machine_is_valid(struct network_machine const *machine) { return machine->valid; }
static boolean network_game_add_machine(struct network_game *game, struct network_machine const *machine) {
    game->machines[(int)machine->machine_index] = *machine; game->machines[(int)machine->machine_index].valid = TRUE; return TRUE;
}
static boolean network_game_server_client_machine_is_joined_to_game(struct network_game_server *server,
    struct network_game_server_client_machine *machine) { (void)server; return (machine->flags & 1) != 0; }
static boolean network_game_server_drop_client_machine(struct network_game_server *server,
    struct network_game_server_client_machine *machine) { (void)server; machine->flags = 0; return TRUE; }
static unsigned long system_milliseconds(void) { return 1000; }
'''

HARNESS = r'''
static struct network_game_server server;
static struct network_connection connections[MAXIMUM_NETWORK_MACHINE_COUNT];
static struct network_game_server_client_machine *joiner(int index, unsigned long address) {
    struct network_game_server_client_machine *machine = &server.client_machines[index];
    memset(machine, 0, sizeof(*machine));
    connections[index].address = address;
    machine->connection = &connections[index]; machine->machine_index = (short)index;
    server.game.machines[index].valid = FALSE;
    return machine;
}
int main(void) {
    /* A machine the game has room for joins. */
    assert(network_game_server_accept_client_machine_into_game(&server, joiner(1, 0x0A000002)));
    /* One whose address is in bans.txt is told it is kept out. */
    banned_address = 0x0A000003;
    assert(!network_game_server_accept_client_machine_into_game(&server, joiner(2, 0x0A000003)));
    assert(network_game_server_last_refusal_code() == _rejection_code_blacklisted_machine);
    /* The code is that of the last machine only: one refused for want of a slot hears the game is not open. */
    {
        struct network_game_server_client_machine *machine = joiner(2, 0x0A000004);
        server.game.machines[2].valid = TRUE;
        assert(!network_game_server_accept_client_machine_into_game(&server, machine));
        assert(network_game_server_last_refusal_code() == _rejection_code_game_is_closed);
    }
    /* One banned by its hardware id, from any address. */
    banned_address = 0; banned_hardware_id = "0123456789abcdef0123456789abcdef";
    strcpy(network_game_server_hardware_ids[3], banned_hardware_id);
    assert(!network_game_server_accept_client_machine_into_game(&server, joiner(3, 0x0A000005)));
    assert(network_game_server_last_refusal_code() == _rejection_code_blacklisted_machine);
    banned_hardware_id = "";
    /* One dropped from this game for cheating. */
    network_game_server_kicked_addresses[0] = 0x0A000006;
    assert(!network_game_server_accept_client_machine_into_game(&server, joiner(3, 0x0A000006)));
    assert(network_game_server_last_refusal_code() == _rejection_code_blacklisted_machine);
    /* The host's own machine is never kept out by the ban list. */
    banned_address = IPV4_LOOPBACK_ADDRESS;
    assert(network_game_server_accept_client_machine_into_game(&server, joiner(0, IPV4_LOOPBACK_ADDRESS)));
    assert(network_game_server_last_refusal_code() == _rejection_code_game_is_closed);
    return 0;
}
'''


@unittest.skipUnless(shutil.which("clang") or shutil.which("cc"), "C compiler required")
class BannedJoinRefusalTests(unittest.TestCase):
    def run_fixture(self, manager):
        production = "\n".join((
            "static short network_game_server_refusal_code = _rejection_code_game_is_closed;",
            block(manager, "short network_game_server_last_refusal_code("),
            block(manager, "boolean network_game_server_accept_client_machine_into_game("),
        ))
        codes = block(PROTOCOL.read_text(), "enum\n{\n\t_rejection_code_version_too_old") + ";"
        with tempfile.TemporaryDirectory(prefix="halo-banned-join-") as folder:
            path = Path(folder) / "banned_join.c"
            path.write_text(PREFIX.replace("/* PROTOCOL */", codes) + production + HARNESS)
            executable = path.with_suffix("")
            compiled = subprocess.run([shutil.which("clang") or shutil.which("cc"), "-std=gnu11", "-O1", "-g", "-Wall",
                                       "-Wextra", "-Werror", "-Wno-unused-function", "-fsanitize=address,undefined",
                                       "-fno-sanitize-recover=undefined", str(path), "-o", str(executable)],
                                      capture_output=True, text=True, timeout=120)
            self.assertEqual(compiled.returncode, 0, compiled.stderr)
            return subprocess.run([str(executable)], capture_output=True, text=True, timeout=30)

    def test_a_banned_machine_is_refused_as_kept_out(self):
        result = self.run_fixture(MANAGER.read_text())
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_a_refusal_that_leaves_the_closed_game_code_fails(self):
        """Negative control: the refusals as they were, saying nothing of why."""
        manager = MANAGER.read_text()
        kept_out = "network_game_server_refusal_code = _rejection_code_blacklisted_machine;"
        self.assertEqual(manager.count(kept_out), 2)
        self.assertNotEqual(self.run_fixture(manager.replace(kept_out, ";")).returncode, 0)

    def test_the_refusal_sent_is_the_code_the_admission_left(self):
        signature = "static boolean network_game_server_handle_message_client_join_game_request("
        handler = HANDLER.read_text()
        # (its definition: a prototype comes first)
        handler = block(handler[handler.rindex(signature):], signature)
        accepted = handler.index("network_game_server_accept_client_machine_into_game(server, server_client_machine)")
        refused = handler.index("rejection.reason = network_game_server_last_refusal_code();")
        self.assertLess(accepted, refused)
        # Between the admission and the refusal nothing else admits a machine, which would replace the code.
        self.assertEqual(handler.count("network_game_server_accept_client_machine_into_game("), 1)
        # What the message says is a code every 0.7 client already reads.
        protocol = PROTOCOL.read_text()
        codes = block(protocol, "enum\n{\n\t_rejection_code_version_too_old")
        self.assertLess(codes.index("_rejection_code_blacklisted_machine"), codes.index("NUMBER_OF_SERVER_REJECTION_CODES"))
        client = (ROOT / "source/networking/network_client_manager.c").read_text()
        self.assertIn("case _rejection_code_blacklisted_machine:", client)


if __name__ == "__main__":
    unittest.main()
