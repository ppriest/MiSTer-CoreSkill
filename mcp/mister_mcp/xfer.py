"""Copy one file to or from the MiSTer, run as a job by mister_put and mister_get.

    xfer.py put pscp plink user@host local remote [resume]
    xfer.py get pscp plink user@host local remote [rm]

The copy goes to <destination>.partial beside the destination; its size is checked against the
source, and only then is it renamed over the destination. A failed or cancelled copy therefore
never leaves a truncated destination. `resume` (put): a failed copy keeps its .partial, and the next
resume copy appends only what is missing, after checking that the partial's bytes are the start of
the local file (md5 of that prefix, both sides); a partial that does not match is started again.
`rm` (get): remove the remote file afterwards. The password
is MISTER_PASSWORD in the environment. The last output line is the result as JSON.
"""
import hashlib
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

mode, pscp, plink, target, local, remote = sys.argv[1:7]
rm_after = "rm" in sys.argv[7:]
resume = "resume" in sys.argv[7:]
pw = os.environ["MISTER_PASSWORD"]


def ssh(cmd):
    p = subprocess.run([plink, "-batch", "-pw", pw, target, cmd], capture_output=True, text=True)
    return p.returncode, p.stdout.strip(), p.stderr.strip()


def fail(msg, cleanup):
    cleanup()
    print(f"FAILED: {msg}", flush=True)
    sys.exit(1)


def copy(src, dst):
    # -scp: pscp otherwise tries SFTP first, which is slower on the MiSTer (0.2 against 4 MB/s
    # for 20 MB, measured), and the remote shell then parses the remote path
    p = subprocess.run([pscp, "-scp", "-batch", "-pw", pw, src, dst], text=True)
    return p.returncode


def local_md5(path, n):
    h = hashlib.md5()
    with open(path, "rb") as f:
        while n > 0:
            b = f.read(min(n, 1 << 20))
            if not b:
                break
            h.update(b)
            n -= len(b)
    return h.hexdigest()


def append_tail(src, offset, dst):
    """Send src[offset:] to be appended to the remote dst: plink with the file on stdin."""
    with open(src, "rb") as f:
        f.seek(offset)
        return subprocess.run([plink, "-batch", "-pw", pw, target, f"cat >> {shlex.quote(dst)}"],
                              stdin=f).returncode


if mode == "put":
    size = Path(local).stat().st_size
    tmp = remote + ".partial"
    clean = (lambda: None) if resume else (lambda: ssh(f"rm -f {shlex.quote(tmp)}"))
    print(f"{local} -> {remote}: {size} bytes, via {tmp}", flush=True)
    rc, _, err = ssh(f"mkdir -p {shlex.quote(os.path.dirname(remote))}")
    if rc:
        fail(f"mkdir: {err}", clean)
    have = 0
    if resume:
        rc, out, _ = ssh(f"stat -c %s {shlex.quote(tmp)}")
        have = int(out) if not rc and out.isdigit() else 0
        if have:
            rc, out, _ = ssh(f"head -c {have} {shlex.quote(tmp)} | md5sum")
            if have > size or rc or out.split()[:1] != [local_md5(local, have)]:
                print(f"partial ({have} bytes) is not the start of {local}; starting again", flush=True)
                have = 0
            else:
                print(f"resuming at {have} of {size} bytes", flush=True)
    if have and have <= size:
        if have < size and append_tail(local, have, tmp):
            fail("append failed (the partial is kept; resume again)", clean)
    elif copy(local, f"{target}:{shlex.quote(tmp)}"):
        fail("pscp failed" + (" (the partial is kept; resume again)" if resume else ""), clean)
    rc, out, err = ssh(f"stat -c %s {shlex.quote(tmp)}")
    if rc or out != str(size):
        fail(f"remote size {out or err!r}, local {size}", lambda: ssh(f"rm -f {shlex.quote(tmp)}"))
    rc, _, err = ssh(f"mv -f {shlex.quote(tmp)} {shlex.quote(remote)}")
    if rc:
        fail(f"mv: {err}", clean)
    print(json.dumps({"remote": remote, "bytes": size}), flush=True)
else:
    tmp = local + ".partial"
    clean = lambda: Path(tmp).unlink(missing_ok=True)
    rc, out, err = ssh(f"stat -c %s {shlex.quote(remote)}")
    if rc:
        fail(f"remote stat: {err}", clean)
    size = int(out)
    print(f"{remote} -> {local}: {size} bytes, via {tmp}", flush=True)
    Path(local).parent.mkdir(parents=True, exist_ok=True)
    if copy(f"{target}:{shlex.quote(remote)}", tmp):
        fail("pscp failed", clean)
    if Path(tmp).stat().st_size != size:
        fail(f"local size {Path(tmp).stat().st_size}, remote {size}", clean)
    os.replace(tmp, local)
    res = {"remote": remote, "local": local, "bytes": size}
    if rm_after:
        rc, _, err = ssh(f"rm -f {shlex.quote(remote)}")
        res["removed"] = not rc
    print(json.dumps(res), flush=True)
