"""A client refuses a host's map name that Windows would open as a device.

Both functions come from production `network_client_manager.c`.
"""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from tools.test_performance_variants import block

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "source/networking/network_client_manager.c"


def function(source, signature):
    return block(source[source.rindex(signature):], signature)


PREFIX = r'''
#include <assert.h>
#include <string.h>
typedef unsigned char boolean;
#define long int
#define TRUE 1
#define FALSE 0
#define NUMBEROF(a) ((int)(sizeof(a)/sizeof((a)[0])))
'''

HARNESS = r'''
static boolean valid(const char *name) {
    char field[64];

    /* (a field exactly as long as the name and its terminator: nothing past it is read) */
    memset(field,'#',sizeof(field));
    strcpy(field,name);
    return network_game_client_map_name_is_valid(field,(int)strlen(name)+1);
}
int main(void) {
    static const char *refused[]={"con","CON","Con","prn","aux","nul","NUL","com1","COM9","com0","lpt1","LPT9",
        "con.map","nul.txt","prn.x.y","aux ","com1.map","lpt3 .map",
        "levels\\test\\con","levels\\test\\nul.map","a\\b\\COM2",
        "../secret","a/b","levels\\..\\x"};
    static const char *accepted[]={"bloodgulch","levels\\test\\bloodgulch\\bloodgulch","com","lpt","console",
        "com10","lpt12","comx","coms","nulls","auxiliary","prnt","c","co","icon","beaver_creek","con1",
        "con\\bloodgulch","nul\\wizard","a.con","x nul"};

    for (unsigned i=0;i<sizeof(refused)/sizeof(refused[0]);i++) assert(!valid(refused[i]));
    for (unsigned i=0;i<sizeof(accepted)/sizeof(accepted[0]);i++) assert(valid(accepted[i]));
    /* A name that does not end within its field is refused, as before. */
    {
        char field[4]={'c','o','n','s'};

        assert(!network_game_client_map_name_is_valid(field,sizeof(field)));
    }
    return 0;
}
'''


@unittest.skipUnless(shutil.which("clang") or shutil.which("cc"), "C compiler required")
class MapNameDeviceTests(unittest.TestCase):
    def test_device_names_are_refused_and_ordinary_names_accepted(self):
        source = SOURCE.read_text()
        production = "\n".join(function(source, signature) for signature in (
            "static boolean network_game_client_map_name_is_device(",
            "static boolean network_game_client_map_name_is_valid(",
        ))
        compiler = shutil.which("clang") or shutil.which("cc")
        with tempfile.TemporaryDirectory(prefix="halo-map-name-") as folder:
            harness = Path(folder) / "harness.c"
            harness.write_text(PREFIX + production + HARNESS)
            executable = Path(folder) / "names"
            compiled = subprocess.run([compiler, "-std=gnu11", "-O1", "-g", "-Wall", "-Wextra", "-Werror",
                                       "-fsanitize=address,undefined", "-fno-sanitize-recover=undefined",
                                       str(harness), "-o", str(executable)],
                                      capture_output=True, text=True, timeout=60)
            self.assertEqual(compiled.returncode, 0, compiled.stderr)
            result = subprocess.run([str(executable)], capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
