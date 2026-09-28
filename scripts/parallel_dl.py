import subprocess, os, sys, concurrent.futures as cf

url = sys.argv[1]; out = sys.argv[2]; nchunks = int(sys.argv[3]) if len(sys.argv) > 3 else 8
# real size via HEAD on the resolved CDN url
r = subprocess.run(["curl", "-sIL", url], capture_output=True, text=True)
size = None
for block in r.stdout.split("\r\n\r\n"):
    for line in block.splitlines():
        if line.lower().startswith("content-length:"):
            v = int(line.split(":")[1].strip())
            if v > 0: size = v
assert size, f"no content-length: {r.stdout[:300]}"
print(f"total {size/1e9:.2f} GB, {nchunks} chunks", flush=True)
chunk = size // nchunks
ranges = [(i*chunk, (size-1) if i == nchunks-1 else ((i+1)*chunk - 1)) for i in range(nchunks)]
tmpdir = out + ".parts"; os.makedirs(tmpdir, exist_ok=True)

def fetch(i, s, e):
    p = f"{tmpdir}/part{i:02d}"
    want = e - s + 1
    for attempt in range(8):
        have = os.path.getsize(p) if os.path.exists(p) else 0
        if have >= want: return i, have
        rs = s + have
        rc = subprocess.run(["curl", "-sL", "--max-time", "3600", "-r", f"{rs}-{e}", "-o", p + ".new",
                             "--speed-time", "60", "--speed-limit", "50000", url]).returncode
        if os.path.exists(p + ".new"):
            with open(p, "ab") as f, open(p + ".new", "rb") as g:
                f.write(g.read())
            os.remove(p + ".new")
        print(f"part{i:02d}: {os.path.getsize(p) if os.path.exists(p) else 0}/{want} (rc={rc})", flush=True)
    raise RuntimeError(f"part {i} failed")

with cf.ThreadPoolExecutor(nchunks) as ex:
    futs = [ex.submit(fetch, i, s, e) for i, (s, e) in enumerate(ranges)]
    for f in cf.as_completed(futs): print("chunk done:", f.result(), flush=True)

with open(out, "wb") as fo:
    for i in range(nchunks):
        with open(f"{tmpdir}/part{i:02d}", "rb") as fi:
            while True:
                b = fi.read(1 << 24)
                if not b: break
                fo.write(b)
final = os.path.getsize(out)
assert final == size, f"size mismatch {final} != {size}"
subprocess.run(["rm", "-rf", tmpdir])
print(f"ALL_DONE {final/1e9:.2f} GB", flush=True)
