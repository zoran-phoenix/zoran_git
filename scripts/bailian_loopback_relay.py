"""Forward opaque TLS to one Bailian workspace via the Windows network."""

import argparse
import re
import select
import socket
from socketserver import BaseRequestHandler, ThreadingTCPServer

class Handler(BaseRequestHandler):
    def handle(self):
        target = self.server.target
        authority = f"{target}:443".encode()

        self.request.settimeout(5)
        packet = b""
        try:
            while b"\r\n\r\n" not in packet and len(packet) < 4096:
                part = self.request.recv(4096 - len(packet))
                if not part:
                    return
                packet += part
            header, end, surplus = packet.partition(b"\r\n\r\n")
            expected = {b"CONNECT " + authority + b" HTTP/1.1", b"CONNECT " + authority + b" HTTP/1.0"}
            if not end or surplus or header.split(b"\r\n", 1)[0] not in expected:
                self.request.sendall(b"HTTP/1.1 403 Forbidden\r\nConnection: close\r\n\r\n")
                return
            with socket.create_connection((target, 443), timeout=10) as upstream:
                self.request.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
                self.request.settimeout(30)
                upstream.settimeout(30)
                while readable := select.select([self.request, upstream], [], [], 30)[0]:
                    for source in readable:
                        block = source.recv(16384)
                        if not block:
                            return
                        destination = upstream if source is self.request else self.request
                        destination.sendall(block)
        except OSError:
            return

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace_id")
    workspace = parser.parse_args().workspace_id
    if not re.fullmatch(r"ws-[a-z0-9]{1,60}", workspace):
        parser.error("Expected a valid Beijing workspace ID")
    with ThreadingTCPServer(("127.0.0.1", 47897), Handler) as server:
        server.target = f"{workspace}.cn-beijing.maas.aliyuncs.com"
        server.daemon_threads = True
        server.serve_forever()


if __name__ == "__main__":
    main()
