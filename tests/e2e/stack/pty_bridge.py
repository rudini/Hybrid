"""Runs a command in a real pseudo-terminal and relays it over pipes: stdin -> terminal, terminal -> stdout.

The acceptance tests drive `hybrid --tui` through it (Node has no pty without a native module); the bytes are
unchanged, a terminal emulator on the other side (xterm.js headless) draws the screen and answers its queries.
Usage: pty_bridge.py <cols> <rows> <command> [args ...]
"""
from __future__ import annotations

import fcntl
import os
import select
import signal
import struct
import subprocess
import sys
import termios


def main() -> int:
    cols, rows, cmd = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3:]
    master, slave = os.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))

    def attach() -> None:
        os.setsid()
        fcntl.ioctl(slave, termios.TIOCSCTTY, 0)

    env = {**os.environ, "TERM": "xterm-256color", "COLORTERM": "truecolor", "PYTHONUNBUFFERED": "1"}
    proc = subprocess.Popen(cmd, stdin=slave, stdout=slave, stderr=slave, env=env, close_fds=True, preexec_fn=attach)
    os.close(slave)
    signal.signal(signal.SIGTERM, lambda *_: proc.terminate())
    stdin, stdout = sys.stdin.fileno(), sys.stdout.fileno()
    inputs = [master, stdin]
    while True:
        try:
            ready, _, _ = select.select(inputs, [], [], 0.05)
        except InterruptedError:
            continue
        if master in ready:
            try:
                data = os.read(master, 65536)
            except OSError:
                data = b""
            if not data:
                break
            os.write(stdout, data)
        if stdin in ready:
            data = os.read(stdin, 65536)
            if data:
                os.write(master, data)
            else:
                inputs.remove(stdin)
        if proc.poll() is not None and master not in select.select([master], [], [], 0.05)[0]:
            break
    return proc.wait()


if __name__ == "__main__":
    sys.exit(main())
