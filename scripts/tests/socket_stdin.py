"""Runs a command with a connected socket as its standard input.

usage: socket_stdin.py COMMAND [ARG...]
"""

import socket
import subprocess
import sys


def main() -> int:
    near, far = socket.socketpair()
    with near, far:
        return subprocess.run(sys.argv[1:], stdin=near, check=False).returncode


if __name__ == "__main__":
    sys.exit(main())
