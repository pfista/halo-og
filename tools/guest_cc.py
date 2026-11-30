#!/usr/bin/env python3
"""Compile one guest source file to its AArch64 ELF object.

The guest (the game as the Android, Mac and iPhone ports run it) is compiled
for arm64_32, which clang only writes as Darwin assembly. So each source
file takes three steps:

    the compiler, with -S         C to Darwin assembly   OBJECT.darwin.s
    tools/android_asm_convert.py  to ELF assembly        OBJECT.s
    the compiler, as assembler    to the object          OBJECT

This runs the three as one command. A compiler cache in front of it
(configure.py --compiler-launcher) then keeps the finished object, and a
source file that has not changed costs one cache lookup instead of the last
two steps as well.

Usage: guest_cc.py --cc=COMPILER [COMPILER OPTIONS] -c SOURCE -o OBJECT

COMPILER is clang, or the Mac or iPhone adapter (tools/macos_guest_cc.py,
tools/ios_guest_cc.py). The options are the compiler's own and reach its
first step unchanged. The two assembly files stay beside the object.
"""

import subprocess
import sys

if __package__:
    from . import android_asm_convert
else:
    import android_asm_convert

ASSEMBLER_TARGET = "--target=aarch64-linux-android"


def main(arguments=None) -> int:
    arguments = list(sys.argv[1:] if arguments is None else arguments)
    compilers = [argument[len("--cc="):] for argument in arguments if argument.startswith("--cc=")]
    options = [argument for argument in arguments if not argument.startswith("--cc=")]
    if "-E" in options:
        # The adapters add their own definitions when they compile, so
        # preprocessed text from here would not be what gets compiled. A
        # cache has to key on the source and the headers it names instead
        # (ccache's depend mode, which tools/android_build.py asks for).
        print("guest_cc.py compiles only; it does not preprocess (-E)", file=sys.stderr)
        return 2
    if len(compilers) != 1 or not compilers[0] or "-c" not in options or "-o" not in options[:-1]:
        print(__doc__, file=sys.stderr)
        return 2
    compiler = compilers[0]
    output = options.index("-o") + 1
    obj = options[output]
    darwin_assembly = obj + ".darwin.s"
    elf_assembly = obj + ".s"

    options[options.index("-c")] = "-S"
    options[output] = darwin_assembly
    status = subprocess.call([compiler, *options])
    if status:
        return status
    try:
        android_asm_convert.convert_file(darwin_assembly, elf_assembly)
    except android_asm_convert.ConvertError as error:
        print(f"{darwin_assembly}: {error}", file=sys.stderr)
        return 1
    return subprocess.call([compiler, ASSEMBLER_TARGET, "-c", elf_assembly, "-o", obj])


if __name__ == "__main__":
    sys.exit(main())
