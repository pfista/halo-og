"""Exercise the public-address formatter and concurrent first use of its salt."""
import ctypes
import hashlib
import os
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from harness import function, read


@pytest.mark.skipif(os.name == "nt", reason="fixture builds a POSIX shared library")
def test_concurrent_addresses(tmp_path):
    formatter = read("port/linux/src/log_address.c")
    fixture = """
#include <stdio.h>
#include <string.h>
#define P2P_SHA256_SIZE 32
int salt_calls, show_full;
static int config_boolean(const char *name) { return show_full; }
static void posix_random_bytes(void *buffer, size_t size) {
    __atomic_add_fetch(&salt_calls, 1, __ATOMIC_RELAXED);
    memset(buffer, 0x55, size);
}
"""
    source = tmp_path / "addresses.c"
    source.write_text("\n".join((fixture, read("port/linux/include/halo_sha256.h"),
                                function(read("port/linux/src/p2p_crypto.c"), "p2p_sha256"),
                                function(read("port/linux/src/p2p.c"), "p2p_hex"),
                                formatter[formatter.index("enum\n{"):])))
    library = tmp_path / "addresses.so"
    subprocess.run([os.environ.get("CC", "clang"), "-shared", "-fPIC", str(source), "-o", str(library)], check=True)
    api = ctypes.CDLL(str(library))
    api.log_address.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
    api.log_address.restype = ctypes.c_char_p
    address = bytes((203, 0, 113, 7))
    expected = b"addr#" + hashlib.sha256(b"\x55" * 16 + b"\x04" + address).hexdigest()[:6].encode()
    barrier = threading.Barrier(8)

    def render(port):
        output = ctypes.create_string_buffer(56)
        barrier.wait(timeout=10)
        return api.log_address(address, 4, port, output, len(output))

    with ThreadPoolExecutor(max_workers=8) as workers:
        assert list(workers.map(render, range(8))) == [expected + b":" + str(p).encode() for p in range(8)]
    assert ctypes.c_int.in_dll(api, "salt_calls").value == 1
    output = ctypes.create_string_buffer(56)
    assert api.log_address(bytes((192, 168, 2, 1)), 4, -1, output, len(output)) == b"192.168.2.1"
    ctypes.c_int.in_dll(api, "show_full").value = 1
    assert api.log_address(address, 4, -1, output, len(output)) == b"203.0.113.7"
