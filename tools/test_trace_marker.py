"""The Linux build's own open() and openat() refuse trace_marker and nothing else.

Production `port/linux/src/posix_trace_marker.c` is compiled as it is and
linked into a small program, so the program's four functions are the game's.
Behind them sits a stand-in for the C library: a shared library that defines
the same four names, records each call that reaches it and passes it on.
What the game's functions hand on (name, directory, path, flags, mode) and
what they return are therefore checked exactly, and real files are opened
through the whole chain.

On Linux the program is built with the flags of the game's own glibc units
(`tools/linux_build.py`) and a second shared library plays the GPU driver:
it is loaded with dlopen and makes its own calls, which must arrive at the
program's functions. Elsewhere only the program's own calls are checked,
with a flag standing in for Linux's O_TMPFILE.
"""
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

from tools import linux_build, linux_link_check

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "port/linux/src/posix_trace_marker.c"
LINUX = sys.platform.startswith("linux")
MAC = sys.platform == "darwin"
# Linux's O_TMPFILE holds O_DIRECTORY's bit; so does the stand-in.
STAND_IN_TMPFILE = [] if LINUX else ["-DO_TMPFILE=(0x08000000|O_DIRECTORY)"]

# The four functions by their link names, whatever <fcntl.h> calls them here.
NAMES = r'''
#include <fcntl.h>
#ifdef __APPLE__
#define LINK_NAME(name) __asm__("_" name)
#else
#define LINK_NAME(name) __asm__(name)
#endif
int marker_open(const char *path, int flags, ...) LINK_NAME("open");
int marker_open64(const char *path, int flags, ...) LINK_NAME("open64");
int marker_openat(int directory, const char *path, int flags, ...) LINK_NAME("openat");
int marker_openat64(int directory, const char *path, int flags, ...) LINK_NAME("openat64");
'''

# The stand-in for the C library. A path that ends in "next-fails" is not
# passed on: it fails with an error the caller could not have made up.
NEXT = r'''
#undef _FILE_OFFSET_BITS
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>

struct next_call { const char *name; int directory, flags, mode, count; char path[1024]; };
static struct next_call last;
const struct next_call *next_last(void) { return &last; }

/* (glibc declares these paths as never null; a volatile keeps the tests for null) */
static int fails(const char *given)
{
    const char *volatile unknown = given;
    const char *path = unknown;
    size_t length = path ? strlen(path) : 0;

    return length >= 10 && !strcmp(path + length - 10, "next-fails");
}

static void record(const char *name, int directory, const char *given, int flags, int mode)
{
    const char *volatile unknown = given;
    const char *path = unknown;

    last.name = name;
    last.directory = directory;
    last.flags = flags;
    last.mode = mode;
    last.count++;
    snprintf(last.path, sizeof(last.path), "%s", path ? path : "(null)");
}

#ifdef __APPLE__
#define C_LIBRARY_NAME(name) (!strcmp(name, "open64") ? "open" : !strcmp(name, "openat64") ? "openat" : name)
#else
#define C_LIBRARY_NAME(name) name
#endif

/* (the functions under test always pass a mode on, so it is always read) */
#define NEXT_OPEN(name) \
    int name(const char *path, int flags, ...) \
    { \
        va_list arguments; \
        int mode; \
        va_start(arguments, flags); \
        mode = va_arg(arguments, int); \
        va_end(arguments); \
        record(#name, AT_FDCWD, path, flags, mode); \
        if (fails(path)) { errno = ENOSPC; return -1; } \
        return ((int (*)(const char *, int, ...))dlsym(RTLD_NEXT, C_LIBRARY_NAME(#name)))(path, flags, mode); \
    }
#define NEXT_OPENAT(name) \
    int name(int directory, const char *path, int flags, ...) \
    { \
        va_list arguments; \
        int mode; \
        va_start(arguments, flags); \
        mode = va_arg(arguments, int); \
        va_end(arguments); \
        record(#name, directory, path, flags, mode); \
        if (fails(path)) { errno = ENOSPC; return -1; } \
        return ((int (*)(int, const char *, int, ...))dlsym(RTLD_NEXT, C_LIBRARY_NAME(#name)))(directory, path, flags, mode); \
    }
NEXT_OPEN(open)
NEXT_OPEN(open64)
NEXT_OPENAT(openat)
NEXT_OPENAT(openat64)
'''

# The GPU driver's part: a library loaded with dlopen that calls the four
# names itself, without a mode, as gpuvis opens trace_marker.
DRIVER = NAMES + r'''
int driver_open(int which, int directory, const char *path, int flags)
{
    switch (which)
    {
    case 0: return marker_open(path, flags);
    case 1: return marker_open64(path, flags);
    case 2: return marker_openat(directory, path, flags);
    default: return marker_openat64(directory, path, flags);
    }
}
'''

HARNESS = NAMES + r'''
#include <dlfcn.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

struct next_call { const char *name; int directory, flags, mode, count; char path[1024]; };
const struct next_call *next_last(void);

enum { NUMBER_OF_NAMES = 4 };
static const char *const names[NUMBER_OF_NAMES] = { "open", "open64", "openat", "openat64" };
static const char *folder;
static int (*driver_open)(int which, int directory, const char *path, int flags);

#define CHECK(condition) \
    do \
    { \
        if (!(condition)) \
        { \
            fprintf(stderr, "line %d, %s: %s is false (errno %d: %s)\n", __LINE__, current, #condition, \
                errno, strerror(errno)); \
            exit(1); \
        } \
    } while (0)
static const char *current = "";

static int at(int which) { return which >= 2; }

/* a call with a mode */
static int open_mode(int which, int directory, const char *path, int flags, int mode)
{
    switch (which)
    {
    case 0: return marker_open(path, flags, mode);
    case 1: return marker_open64(path, flags, mode);
    case 2: return marker_openat(directory, path, flags, mode);
    default: return marker_openat64(directory, path, flags, mode);
    }
}

/* a call without one, from this program or from the driver */
static int open_plain(int which, int directory, const char *path, int flags)
{
    if (driver_open)
        return driver_open(which, directory, path, flags);
    switch (which)
    {
    case 0: return marker_open(path, flags);
    case 1: return marker_open64(path, flags);
    case 2: return marker_openat(directory, path, flags);
    default: return marker_openat64(directory, path, flags);
    }
}

static const char *in_folder(const char *name)
{
    static char paths[8][1024];
    static int next;
    char *path = paths[next++ % 8];

    snprintf(path, sizeof(paths[0]), "%s/%s", folder, name);
    return path;
}

static void expect_contents(int descriptor)
{
    char text[64] = "";

    CHECK(descriptor >= 0);
    CHECK(read(descriptor, text, sizeof(text) - 1) == 14);
    CHECK(!strcmp(text, "ordinary file\n"));
    CHECK(!close(descriptor));
}

/* the call reached the stand-in under the same name, unchanged */
static void expect_passed(int which, int directory, const char *path, int flags, int mode)
{
    const struct next_call *call = next_last();

    CHECK(!strcmp(call->name, names[which]));
    CHECK(!strcmp(call->path, path));
    CHECK(call->flags == flags);
    CHECK(call->mode == mode);
    CHECK(call->directory == (at(which) ? directory : AT_FDCWD));
}

/* ordinary files open as they always did */
static void files(int which)
{
    const char *plain = in_folder("plain.txt");
    int count = next_last()->count;
    int descriptor;

    expect_contents(open_plain(which, AT_FDCWD, plain, O_RDONLY));
    expect_passed(which, AT_FDCWD, plain, O_RDONLY, 0);
    CHECK(next_last()->count == count + 1);
    if (at(which))
    {
        /* a name inside a folder that is given by its descriptor */
        int directory = open_plain(which, AT_FDCWD, folder, O_RDONLY | O_DIRECTORY);

        CHECK(directory >= 0);
        expect_contents(open_plain(which, directory, "plain.txt", O_RDONLY));
        expect_passed(which, directory, "plain.txt", O_RDONLY, 0);
        errno = 0;
        CHECK(open_plain(which, directory, "trace_marker", O_WRONLY) == -1 && errno == EACCES);
        CHECK(!close(directory));
    }
    /* failures come back with the C library's error */
    errno = 0;
    CHECK(open_plain(which, AT_FDCWD, in_folder("missing"), O_RDONLY) == -1 && errno == ENOENT);
    errno = 0;
    CHECK(open_plain(which, AT_FDCWD, plain, O_RDONLY | O_DIRECTORY) == -1 && errno == ENOTDIR);
    errno = 0;
    CHECK(open_plain(which, AT_FDCWD, in_folder("next-fails"), O_RDONLY) == -1 && errno == ENOSPC);
    /* no path at all is the C library's to refuse, not a fault here */
    count = next_last()->count;
    errno = 0;
    CHECK(open_plain(which, AT_FDCWD, NULL, O_RDONLY) == -1 && errno == EFAULT);
    CHECK(next_last()->count == count + 1 && !strcmp(next_last()->path, "(null)"));
    /* a folder opens without a mode: none is read, and none is passed on */
    descriptor = open_plain(which, AT_FDCWD, folder, O_RDONLY | O_DIRECTORY);
    CHECK(descriptor >= 0 && !close(descriptor));
    expect_passed(which, AT_FDCWD, folder, O_RDONLY | O_DIRECTORY, 0);
    /* only the kernel's two file names are refused: a longer name that
    holds one, and a file in a folder whose name holds one, are ordinary files */
    expect_contents(open_plain(which, AT_FDCWD, in_folder("disc_trace_marker_backup.iso"), O_RDONLY));
    expect_contents(open_plain(which, AT_FDCWD, in_folder("trace_marker_raw.txt"), O_RDONLY));
    expect_contents(open_plain(which, AT_FDCWD, in_folder("my_trace_marker/maps/plain.txt"), O_RDONLY));
    expect_contents(open_plain(which, AT_FDCWD, in_folder("trace_marker/trace_marker.txt"), O_RDONLY));
}

/* the mode goes on exactly when the flags call for one */
static void modes(int which)
{
    static const int permissions[2] = { 0640, 0604 };
    const char *sink = in_folder("next-fails");
    char name[64];
    int index;

    for (index = 0; index < 2; index++)
    {
        struct stat information;
        const char *path;
        int descriptor;

        snprintf(name, sizeof(name), "created-%s-%d", names[which], index);
        path = in_folder(name);
        descriptor = open_mode(which, AT_FDCWD, path, O_WRONLY | O_CREAT | O_EXCL, permissions[index]);
        CHECK(descriptor >= 0);
        expect_passed(which, AT_FDCWD, path, O_WRONLY | O_CREAT | O_EXCL, permissions[index]);
        CHECK(!fstat(descriptor, &information) && (information.st_mode & 07777) == permissions[index]);
        CHECK(!close(descriptor));
        errno = 0;
        CHECK(open_mode(which, AT_FDCWD, path, O_WRONLY | O_CREAT | O_EXCL, 0600) == -1 && errno == EEXIST);
    }
    errno = 0;
    CHECK(open_mode(which, 77, sink, O_WRONLY | O_CREAT | O_APPEND, 0640) == -1 && errno == ENOSPC);
    expect_passed(which, 77, sink, O_WRONLY | O_CREAT | O_APPEND, 0640);
    CHECK(open_mode(which, 77, sink, O_TMPFILE | O_RDWR, 0600) == -1);
    expect_passed(which, 77, sink, O_TMPFILE | O_RDWR, 0600);
    /* O_DIRECTORY is one bit of O_TMPFILE: on its own it brings no mode,
    so an argument that follows it is not passed on as one */
    CHECK(open_mode(which, 77, sink, O_RDONLY | O_DIRECTORY, 0777) == -1);
    expect_passed(which, 77, sink, O_RDONLY | O_DIRECTORY, 0);
    CHECK(open_mode(which, 77, sink, O_RDONLY, 0777) == -1);
    expect_passed(which, 77, sink, O_RDONLY, 0);
}

/* trace_marker is refused before the C library sees it; other files go on opening */
static void refused(int which)
{
    static const char *const markers[3] = { "tracing/trace_marker", "tracing/trace_marker_raw",
        "my_trace_marker/trace_marker" };
    int index;

    for (index = 0; index < 3; index++)
    {
        const char *marker = in_folder(markers[index]);
        int count = next_last()->count;

        CHECK(!access(marker, W_OK));
        errno = 0;
        CHECK(open_plain(which, AT_FDCWD, marker, O_WRONLY) == -1 && errno == EACCES);
        errno = 0;
        CHECK(open_plain(which, AT_FDCWD, marker, O_WRONLY | O_CLOEXEC) == -1 && errno == EACCES);
        CHECK(next_last()->count == count);
    }
    expect_contents(open_plain(which, AT_FDCWD, in_folder("plain.txt"), O_RDONLY));
}

/* HALO_GPU_TRACE_MARKERS lets it through */
static void allowed(int which)
{
    const char *marker = in_folder("tracing/trace_marker");
    int descriptor = open_plain(which, AT_FDCWD, marker, O_WRONLY | O_APPEND);

    CHECK(descriptor >= 0);
    expect_passed(which, AT_FDCWD, marker, O_WRONLY | O_APPEND, 0);
    CHECK(write(descriptor, names[which], strlen(names[which])) == (long)strlen(names[which]));
    CHECK(!close(descriptor));
}

int main(int count, char **arguments)
{
    void (*check)(int which);
    int which;

    if (count < 3)
        return 2;
    folder = arguments[2];
    current = arguments[1];
    umask(0);
    check = !strcmp(arguments[1], "files") ? files : !strcmp(arguments[1], "modes") ? modes :
        !strcmp(arguments[1], "refused") ? refused : !strcmp(arguments[1], "allowed") ? allowed : NULL;
    if (!check)
        return 2;
    if (count > 3)
    {
        /* as a GL driver is loaded: at run time, its names bound to whoever defines them first */
        void *driver = dlopen(arguments[3], RTLD_NOW | RTLD_LOCAL);

        if (!driver)
        {
            fprintf(stderr, "%s\n", dlerror());
            return 2;
        }
        driver_open = (int (*)(int, int, const char *, int))dlsym(driver, "driver_open");
        if (!driver_open)
            return 2;
    }
    for (which = 0; which < NUMBER_OF_NAMES; which++)
        check(which);
    return 0;
}
'''


def compiler():
    # (on Linux the flags are the game's, which are clang's)
    return shutil.which("clang") or (None if LINUX else shutil.which("cc"))


def library_name(name):
    return f"lib{name}.dylib" if MAC else f"lib{name}.so"


@unittest.skipUnless(compiler() and (LINUX or MAC), "clang on Linux or macOS required")
class TraceMarkerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.build = tempfile.TemporaryDirectory(prefix="halo-trace-marker-")
        cls.addClassCleanup(cls.build.cleanup)
        cls.directory = Path(cls.build.name).resolve()
        # the game's glibc units are 32-bit; so is everything here on Linux
        cls.machine = ["--target=i686-linux-gnu", "-m32"] if LINUX else []
        cls.next = cls.library("next", NEXT, ["-ldl"] if LINUX else [])
        cls.driver = cls.library("driver", DRIVER, []) if LINUX else None
        cls.program = cls.link("marker", SOURCE)

    @classmethod
    def run_compiler(cls, *arguments):
        result = subprocess.run([compiler(), *map(str, arguments)], cwd=cls.directory,
                                capture_output=True, text=True, timeout=120)
        if result.returncode:
            raise AssertionError(" ".join(map(str, arguments)) + "\n" + result.stdout + result.stderr)

    @classmethod
    def library(cls, name, text, libraries):
        source = cls.directory / f"{name}.c"
        source.write_text(text)
        output = cls.directory / library_name(name)
        cls.run_compiler(*cls.machine, "-std=gnu11", "-D_GNU_SOURCE", "-O1", "-g", "-Wall", "-fPIC",
                         "-shared", *(["-Wl,-install_name," + str(output)] if MAC else []),
                         source, "-o", output, *libraries)
        return output

    @classmethod
    def link(cls, name, production):
        """The program with the game's file, or with another in its place."""
        harness = cls.directory / "harness.c"
        harness.write_text(HARNESS)
        output = cls.directory / name
        if LINUX:
            # as tools/linux_build.py compiles a posix_*.c and links the game
            flags = [*linux_build.POSIX_FLAGS, "-march=x86-64"]
            link = ["--target=i686-linux-gnu", "-m32", "-no-pie", "-g", *linux_build.trace_marker_ldflags(), "-ldl"]
        else:
            flags = ["-std=gnu11", "-O2", "-g", "-Wall", *STAND_IN_TMPFILE]
            link = []
        objects = []
        for source in (harness, production):
            objects.append(cls.directory / f"{name}-{source.stem}.o")
            cls.run_compiler(*flags, "-c", source, "-o", objects[-1])
        # the stand-in before the C library, where a library given to LD_PRELOAD is
        cls.run_compiler(*objects, cls.next, *link, "-o", output)
        return output

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="halo-trace-marker-run-")
        self.addCleanup(self.temporary.cleanup)
        self.folder = Path(self.temporary.name).resolve()
        (self.folder / "plain.txt").write_text("ordinary file\n")
        for ordinary in ("disc_trace_marker_backup.iso", "trace_marker_raw.txt", "my_trace_marker/maps/plain.txt",
                         "trace_marker/trace_marker.txt"):
            (self.folder / ordinary).parent.mkdir(parents=True, exist_ok=True)
            (self.folder / ordinary).write_text("ordinary file\n")
        (self.folder / "tracing").mkdir()
        for marker in (self.folder / "tracing/trace_marker", self.folder / "tracing/trace_marker_raw",
                       self.folder / "my_trace_marker/trace_marker"):
            marker.write_bytes(b"")
            marker.chmod(0o666)

    def run_program(self, check, *, program=None, driver=None, setting=None):
        environment = {name: value for name, value in os.environ.items() if name != "HALO_GPU_TRACE_MARKERS"}
        if setting is not None:
            environment["HALO_GPU_TRACE_MARKERS"] = setting
        return subprocess.run([str(program or self.program), check, str(self.folder), *([str(driver)] if driver else [])],
                              env=environment, capture_output=True, text=True, timeout=60)

    def expect(self, check, **options):
        result = self.run_program(check, **options)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_ordinary_files_open_as_before_and_failures_keep_their_error(self):
        self.expect("files")

    def test_flags_and_mode_are_passed_on_unchanged(self):
        self.expect("modes")
        for name in ("open", "open64", "openat", "openat64"):
            self.assertEqual(stat.S_IMODE((self.folder / f"created-{name}-0").stat().st_mode), 0o640)
            self.assertEqual(stat.S_IMODE((self.folder / f"created-{name}-1").stat().st_mode), 0o604)

    def test_trace_marker_is_refused_unless_the_setting_allows_it(self):
        for setting in (None, "", "0"):
            with self.subTest(setting=setting):
                self.expect("refused", setting=setting)
                self.assertEqual((self.folder / "tracing/trace_marker").read_bytes(), b"")
        self.expect("allowed", setting="1")
        self.assertEqual((self.folder / "tracing/trace_marker").read_bytes(), b"openopen64openatopenat64")

    @unittest.skipUnless(LINUX, "a shared library's calls reach the program's functions only on Linux")
    def test_a_loaded_library_reaches_the_programs_functions(self):
        self.assertLessEqual(set(linux_build.TRACE_MARKER_EXPORTS), linux_link_check.exported_names(str(self.program)))
        self.expect("files", driver=self.driver)
        self.expect("refused", driver=self.driver)
        self.expect("allowed", driver=self.driver, setting="1")

    @unittest.skipUnless(LINUX, "the game's link check reads an ELF program")
    def test_the_link_check_requires_the_exported_names(self):
        def check(program, *objects):
            response = self.directory / f"{program.name}.rsp"
            response.write_text("".join(f"'{self.directory / name}'\n" for name in objects))
            return subprocess.run([sys.executable, linux_link_check.__file__, str(response), str(program), "--exports",
                                   ",".join(linux_build.TRACE_MARKER_EXPORTS)], capture_output=True, text=True)

        without = self.directory / "unexported.c"
        without.write_text("typedef int nothing_in_place_of_the_games_file;\n")
        accepted = check(self.program, "marker-harness.o", "marker-posix_trace_marker.o")
        self.assertEqual(accepted.returncode, 0, accepted.stdout + accepted.stderr)
        refused = check(self.link("unexported", without), "unexported-harness.o", "unexported-unexported.o")
        self.assertEqual(refused.returncode, 1, refused.stdout + refused.stderr)
        self.assertIn("does not export open, open64, openat, openat64", refused.stdout)

    def test_the_refusal_is_the_games_files_doing(self):
        """A program without the game's file has the stand-in's four functions, which open trace_marker."""
        without = self.directory / "without.c"
        without.write_text("typedef int nothing_in_place_of_the_games_file;\n")
        program = self.link("without", without)
        for driver in (None, self.driver) if LINUX else (None,):
            with self.subTest(driver=driver):
                result = self.run_program("refused", program=program, driver=driver)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn("== -1 && errno == EACCES is false", result.stderr)


if __name__ == "__main__":
    unittest.main()
