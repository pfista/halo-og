"""Unittest-compatible tests for tools/linux_link_check.py overlap detection."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from tools import linux_link_check

LLVM_BIN = Path(os.environ.get("HALO_MACOS_LLVM_BIN", "/opt/homebrew/opt/llvm@22/bin"))


def find_elf_toolchain():
    clang = str(LLVM_BIN / "clang") if (LLVM_BIN / "clang").is_file() else shutil.which("clang")
    nm = str(LLVM_BIN / "llvm-nm") if (LLVM_BIN / "llvm-nm").is_file() else shutil.which("llvm-nm")
    if not nm and sys.platform.startswith("linux"):
        nm = shutil.which("nm")
    return clang, nm


class LinuxLinkCheckTests(unittest.TestCase):
    def test_rejects_redundant_halo_linker_common_fallbacks(self):
        clang, nm = find_elf_toolchain()
        if not clang or not nm:
            self.skipTest("clang and llvm-nm required to test ELF objects")

        with tempfile.TemporaryDirectory(prefix="halo-link-check-") as directory:
            tmp = Path(directory)

            def compile_elf(name: str, text: str) -> Path:
                source = tmp / f"{name}.c"
                output = tmp / f"{name}.o"
                source.write_text(text, encoding="utf-8")
                subprocess.run(
                    [clang, "--target=x86_64-linux-gnu", "-fcommon", "-c", "-o", str(output), str(source)],
                    check=True,
                    capture_output=True,
                    text=True,
                )
                return output

            common = compile_elf(
                "halo_linker_common",
                "__attribute__((weak, aligned(16))) unsigned char owned_global[4];\n"
                "__attribute__((weak)) void owned_fn(void) {}\n"
                "__attribute__((weak, aligned(16))) unsigned char missing_global[4];\n",
            )
            user = compile_elf(
                "user",
                "extern unsigned char missing_global[4]; int read_it(void) { return missing_global[0]; }\n",
            )
            local = compile_elf(
                "local",
                "static int owned_global; int use_local(void) { return owned_global; }\n",
            )
            owner_data = compile_elf("owner_data", "int owned_global;\n")
            owner_fn = compile_elf("owner_fn", "void owned_fn(void) {}\n")

            env = dict(os.environ)
            env["PATH"] = f"{Path(nm).parent}:{env.get('PATH', '')}"

            def check(*objects: Path) -> subprocess.CompletedProcess:
                response = tmp / "objects.rsp"
                response.write_text("\n".join(f"'{o}'" for o in objects), encoding="utf-8")
                return subprocess.run(
                    [sys.executable, linux_link_check.__file__, str(response)],
                    env=env,
                    capture_output=True,
                    text=True,
                )

            ok = check(common, user, local)
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)

            bad_data = check(common, user, owner_data)
            self.assertEqual(bad_data.returncode, 1, bad_data.stdout + bad_data.stderr)
            self.assertIn("owned_global", bad_data.stdout)

            bad_fn = check(common, user, owner_fn)
            self.assertEqual(bad_fn.returncode, 1, bad_fn.stdout + bad_fn.stderr)
            self.assertIn("owned_fn", bad_fn.stdout)


if __name__ == "__main__":
    unittest.main()
