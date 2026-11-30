"""The telnet console drops a client that sends an HTTP request instead of running its lines.

The line test, the disconnect and the buffer loop come from production
`telnet_console.c`. The transport and the script engine are stubs that record
what would have run.
"""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from tools.test_performance_variants import block

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "source/networking/telnet_console.c"


def function(source, signature):
    return block(source[source.rindex(signature):], signature)


PREFIX = r'''
#include <assert.h>
#include <ctype.h>
#include <stdarg.h>
#include <string.h>
typedef unsigned char boolean;
#define long int
#define TRUE 1
#define FALSE 0
#define NUMBEROF(a) ((int)(sizeof(a)/sizeof((a)[0])))
#define HALO_PORT_MAXIMUM_NETWORK_PLAYERS 16
#define csstrncmp strncmp
#define csstrncpy strncpy
#define csstrncat strncat
#define csstrlen (int)strlen
enum { TELNET_CLIENT_BUFFER_SIZE = 128 };
struct transport_endpoint { int open; };
struct telnet_client { struct transport_endpoint *endpoint; char buffer[TELNET_CLIENT_BUFFER_SIZE]; };
static char ran[8][TELNET_CLIENT_BUFFER_SIZE];
static int run_count,written,deleted,errors;
static boolean console_process_menu_check_command(const char *line) { (void)line;return FALSE; }
static boolean console_process_native_command(const char *line) { (void)line;return FALSE; }
static boolean hs_compile_and_evaluate(const char *line) { assert(run_count<8);strcpy(ran[run_count++],line);return TRUE; }
static void telnet_client_write(struct telnet_client *client,const char *text,int size) { (void)client;(void)text;written+=size; }
static void delete_transport_endpoint(struct transport_endpoint *endpoint) { endpoint->open=0;deleted++; }
static void error(int level,const char *format,...) { (void)level;(void)format;errors++; }
'''

HARNESS = r'''
static struct transport_endpoint endpoint;
static struct telnet_client client;
static boolean send(const char *text) {
    char buffer[1024];

    strcpy(buffer,text);
    return process_telnet_client_buffer(buffer,(int)strlen(text),&client);
}
static void connect(void) {
    memset(&client,0,sizeof(client));endpoint.open=1;client.endpoint=&endpoint;
    run_count=written=deleted=errors=0;memset(ran,0,sizeof(ran));
}
int main(void) {
    /* A script line runs, as before. */
    connect();
    assert(send("(game_speed 1)\r\n") && run_count==1 && !strcmp(ran[0],"(game_speed 1)") && client.endpoint);
    assert(send("sv_status\n(print \"GETTING on\")\r") && run_count==3 && client.endpoint);

    /* A browser's request: dropped at its first line, and nothing after it runs. */
    connect();
    assert(send("POST / HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: text/plain\r\n\r\n(quit)\r\n"));
    assert(!run_count && !client.endpoint && deleted==1 && errors==1 && !endpoint.open);

    /* Every method, and a request line however it begins. */
    {
        static const char *lines[]={"GET /x HTTP/1.0","PUT /","HEAD /","DELETE /","OPTIONS *","PATCH /",
            "CONNECT example:80","TRACE /","get / HTTP/1.1","(print 1) HTTP/1.1"};

        for (int i=0;i<10;i++) {
            char line[160];

            connect();
            strcpy(line,lines[i]);strcat(line,"\r\n(quit)\r\n");
            assert(send(line) && !run_count && !client.endpoint && deleted==1);
        }
    }

    /* The request split across reads is still one line. */
    connect();
    assert(send("GE") && client.endpoint && !run_count);
    assert(send("T / HTTP/1.1\r\n(quit)\r\n") && !run_count && !client.endpoint);

    /* Words that only look like a method are scripts. */
    connect();
    assert(send("GETTY\r\n") && send("POSTAL 1\r\n") && send("(set HTTP 1)\r\n") && run_count==3 && client.endpoint);
    return 0;
}
'''


@unittest.skipUnless(shutil.which("clang") or shutil.which("cc"), "C compiler required")
class TelnetHttpTests(unittest.TestCase):
    def test_an_http_request_runs_nothing(self):
        source = SOURCE.read_text()
        production = "\n".join(function(source, signature) for signature in (
            "static void telnet_client_disconnect(",
            "static boolean telnet_line_is_http(",
            "static boolean process_telnet_client_buffer(",
        ))
        compiler = shutil.which("clang") or shutil.which("cc")
        with tempfile.TemporaryDirectory(prefix="halo-telnet-http-") as folder:
            harness = Path(folder) / "harness.c"
            harness.write_text(PREFIX + production + HARNESS)
            executable = Path(folder) / "telnet"
            compiled = subprocess.run([compiler, "-std=gnu11", "-O1", "-g", "-Wall", "-Wextra", "-Werror",
                                       "-Wno-unused-function", "-fsanitize=address,undefined",
                                       "-fno-sanitize-recover=undefined", str(harness), "-o", str(executable)],
                                      capture_output=True, text=True, timeout=60)
            self.assertEqual(compiled.returncode, 0, compiled.stderr)
            result = subprocess.run([str(executable)], capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
