"""The halt screen names the Halo OG release and lists the newest errors first.

The label and the error list come from production `main.c`; the version
comes from `halo_og_version.h`.
"""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from tools.test_performance_variants import block

ROOT = Path(__file__).resolve().parents[1]
MAIN = ROOT / "source/main/main.c"
VERSION = ROOT / "port/linux/include/halo_og_version.h"


def function(source, signature):
    return block(source[source.rindex(signature):], signature)


PREFIX = r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
#define _snprintf snprintf
'''

HARNESS = r'''
int main(void) {
    char label[96],small[12],many[4096],line[400];
    const char *tail;

    main_native_build_label(label,sizeof(label));
    assert(!strcmp(label,"Halo OG " HALO_OG_VERSION " (" PLATFORM "), engine " HALO_OG_ENGINE_BUILD_NUMBER));
    /* A label that does not fit is cut and terminated. */
    memset(small,'#',sizeof(small));
    main_native_build_label(small,sizeof(small));
    assert(strlen(small)<sizeof(small) && !strncmp(small,"Halo OG ",8));

    assert(!strcmp(main_native_error_tail(""),"No recent messages.\r\n"));
    assert(!strcmp(main_native_error_tail("\r\n\r\n"),"No recent messages.\r\n"));
    /* The newest line is first, and blank lines are left out. */
    assert(!strcmp(main_native_error_tail("first\r\n\r\nsecond\r\nthird"),"third\r\nsecond\r\nfirst\r\n"));
    /* The marker of dropped errors is not an error. */
    assert(!strcmp(main_native_error_tail("[...too many errors to print...]\r\nreal\r\n"),"real\r\n"));

    /* Only the last eight lines, newest first. */
    many[0]=0;
    for (int i=1;i<=30;i++) { snprintf(line,sizeof(line),"error %d\r\n",i);strcat(many,line); }
    tail=main_native_error_tail(many);
    assert(!strncmp(tail,"error 30\r\nerror 29\r\n",20));
    assert(strstr(tail,"error 23\r\n") && !strstr(tail,"error 22\r\n"));

    /* A long line is cut to 110 characters and marked, and eight of them fit the buffer. */
    many[0]=0;
    for (int i=0;i<8;i++) {
        memset(line,'a'+i,300);line[300]=0;strcat(many,line);strcat(many,"\n");
    }
    tail=main_native_error_tail(many);
    assert(strlen(tail)==8*(110+3+2));
    for (int i=0;i<8;i++) {
        const char *row=tail+i*(110+3+2);

        for (int c=0;c<110;c++) assert(row[c]=='a'+(7-i));
        assert(!strncmp(row+110,"...\r\n",5));
    }
    /* A line of exactly 110 characters is whole. */
    memset(line,'z',110);line[110]=0;
    tail=main_native_error_tail(line);
    assert(strlen(tail)==112 && !strstr(tail,"..."));
    return 0;
}
'''


@unittest.skipUnless(shutil.which("clang") or shutil.which("cc"), "C compiler required")
class HaltScreenTests(unittest.TestCase):
    def build(self, folder, define, platform):
        source = MAIN.read_text()
        production = "\n".join(function(source, signature) for signature in (
            "static void main_native_build_label(",
            "static char const *main_native_error_tail(",
        ))
        harness = Path(folder) / f"harness-{platform}.c"
        harness.write_text(PREFIX + VERSION.read_text() + production + HARNESS)
        executable = Path(folder) / f"halt-{platform}"
        compiler = shutil.which("clang") or shutil.which("cc")
        compiled = subprocess.run([compiler, "-std=gnu11", "-O1", "-g", "-Wall", "-Wextra", "-Werror",
                                   "-fsanitize=address,undefined", "-fno-sanitize-recover=undefined",
                                   *define, f'-DPLATFORM="{platform}"', str(harness), "-o", str(executable)],
                                  capture_output=True, text=True, timeout=60)
        self.assertEqual(compiled.returncode, 0, compiled.stderr)
        return executable

    def test_label_and_newest_errors_first_on_every_platform(self):
        # The Mac and iPhone builds also define HALO_ANDROID, for the guest's calling convention.
        platforms = (
            (["-DHALO_ANDROID", "-DHALO_MACOS", "-DHALO_IOS"], "iPhone"),
            (["-DHALO_ANDROID", "-DHALO_MACOS"], "Mac"),
            (["-DHALO_ANDROID"], "Android"),
            (["-DHALO_WINDOWS"], "Windows"),
            ([], "Linux"),
        )
        with tempfile.TemporaryDirectory(prefix="halo-halt-screen-") as folder:
            for define, platform in platforms:
                with self.subTest(platform=platform):
                    result = subprocess.run([str(self.build(folder, define, platform))],
                                            capture_output=True, text=True, timeout=30)
                    self.assertEqual(result.returncode, 0, result.stderr)

    def test_the_halt_screen_and_version_command_use_them(self):
        source = MAIN.read_text()
        halt = function(source, "void halt_and_catch_fire(")
        self.assertIn("main_native_build_label(label, sizeof(label));", halt)
        self.assertIn("main_native_error_tail(error_get()));", halt)
        # The Xbox's own text stays for a build that is not a native one.
        self.assertIn('"halobeta xbox 01.01.14.2342 built at: Jan 14 2002 12:49:20"', halt)
        version = function(source, "void main_print_version(")
        self.assertIn("main_native_build_label(label, sizeof(label));", version)


if __name__ == "__main__":
    unittest.main()
