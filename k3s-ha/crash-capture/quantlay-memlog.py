#!/usr/bin/env python3
"""spark2: every 10 s, one line of memory/thermal/cgroup facts to the journal and to spark1 (UDP
6666), so the minutes before a silent reset are on record off-box."""
import glob, os, socket, subprocess, time
sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
def meminfo():
    out = {}
    for line in open("/proc/meminfo"):
        k, v = line.split(":", 1); out[k] = int(v.split()[0]) // 1024
    return out
def cg(path):
    try: return int(open(path).read()) // (1024 * 1024)
    except Exception: return -1
def top():
    try:
        ps = subprocess.run(["ps", "-eo", "rss=,comm=", "--sort=-rss"], capture_output=True, text=True, timeout=5).stdout.split("\n")[:5]
        return ";".join(f"{l.split()[1][:14]}:{int(l.split()[0])//1024}" for l in ps if l.strip())
    except Exception: return "?"
def temps():
    vals = []
    for p in sorted(glob.glob("/sys/class/thermal/thermal_zone*/temp"))[:6]:
        try: vals.append(str(int(open(p).read()) // 1000))
        except Exception: pass
    return ",".join(vals)
while True:
    m = meminfo()
    line = (f"memlog avail={m.get('MemAvailable')} free={m.get('MemFree')} cached={m.get('Cached')} shmem={m.get('Shmem')} "
            f"committed={m.get('Committed_AS')} slab={m.get('Slab')} kubepods={cg('/sys/fs/cgroup/kubepods.slice/memory.current')} "
            f"user={cg('/sys/fs/cgroup/user.slice/memory.current')} temps={temps()} top={top()} load={os.getloadavg()[0]:.2f}")
    try: subprocess.run(["logger", "-t", "memlog", line[7:]], timeout=5)
    except Exception: pass
    try: sock.sendto(line.encode(), ("10.10.12.1", 6666))
    except Exception: pass
    time.sleep(10)
