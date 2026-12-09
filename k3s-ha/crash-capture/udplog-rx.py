#!/usr/bin/env python3
"""spark1: receive spark2's netconsole and memlog datagrams on UDP 6666 and append them, with a
receive timestamp, to /var/log/udplog/spark2.log (rotated at 64 MB, 8 kept). Plain UDP so the
last lines of a dying kernel still arrive; nothing to install."""
import os, socket, time
PORT, DIR, LIMIT, KEEP = 6666, "/var/log/udplog", 64 * 1024 * 1024, 8
os.makedirs(DIR, exist_ok=True)
path = os.path.join(DIR, "spark2.log")
sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.bind(("0.0.0.0", PORT))
def rotate():
    if os.path.exists(path) and os.path.getsize(path) > LIMIT:
        for i in range(KEEP - 1, 0, -1):
            src, dst = f"{path}.{i}", f"{path}.{i + 1}"
            if os.path.exists(src): os.replace(src, dst)
        os.replace(path, f"{path}.1")
while True:
    data, (host, _) = sock.recvfrom(65535)
    rotate()
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
    with open(path, "ab") as f:
        for line in data.splitlines():
            f.write(f"{stamp} {host} ".encode() + line.rstrip() + b"\n")
