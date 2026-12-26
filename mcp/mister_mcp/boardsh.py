"""Run one shell command on the MiSTer as a job (mister_shell), its output streamed to the job log.

    boardsh.py user@host timeout_s

The command is MISTER_COMMAND and the password MISTER_PASSWORD, both in the environment. It has its
own SSH connection, so a long command does not share the server's. The exit code is the command's;
124 when it ran out of time.

SSH does not kill a remote command when the connection goes. So the command runs in its own process
group, with a watcher that reads the channel's stdin and kills the group at end of file: a
cancelled job (this process killed) or a dropped connection leaves nothing running. A process the
command left in the background with & outlives a command that ended by itself.
"""
import os
import shlex
import sys
import time

# exec 3<&0: a background job's stdin is /dev/null unless redirected explicitly.
WRAP = """exec 3<&0
setsid sh -c {cmd} </dev/null 3<&- &
p=$!
( cat <&3 >/dev/null; kill -TERM -$p; sleep 2; kill -KILL -$p ) >/dev/null 2>&1 &
w=$!
exec 3<&-
wait $p; rc=$?
kill $w 2>/dev/null
exit $rc
"""


def wrapped(cmd):
    return WRAP.format(cmd=shlex.quote(cmd))


def main():
    from mister_mcp.link import Link

    user, host = sys.argv[1].split("@", 1)
    limit = int(sys.argv[2])
    out = sys.stdout.buffer
    client = Link()._client_for(host, user, os.environ["MISTER_PASSWORD"])
    ch = client.get_transport().open_session()
    ch.set_combine_stderr(True)
    ch.exec_command(wrapped(os.environ["MISTER_COMMAND"]))
    end = time.time() + limit
    timed_out = False
    # until the exit status, not end of file: a process left in the background holds the output open
    while True:
        if ch.recv_ready():
            out.write(ch.recv(65536))
            out.flush()
        elif ch.exit_status_ready():
            break
        elif ch.closed or not client.get_transport().is_active():
            print("\nFAILED: the connection to the board dropped", flush=True)
            return 255
        elif not timed_out and time.time() > end:
            timed_out = True
            ch.shutdown_write()                  # the watcher kills the command
            end = time.time() + 10
        elif timed_out and time.time() > end:
            break
        else:
            time.sleep(0.05)
    if timed_out:
        print(f"\nTIMED OUT after {limit} s; the command was killed", flush=True)
        return 124
    rc = ch.recv_exit_status()
    client.close()
    return rc


if __name__ == "__main__":
    sys.exit(main())
