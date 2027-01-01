"""Gh0st OS integration. Without Gh0st (stock OS) everything here does nothing.

- The shell link: say hello, hear pause/resume and notification actions,
  ask to keep the screen on, show toasts.
- Notices: files in Gh0st's notify folder, with action chips that come back
  through the shell link as ("action", tag, action).

APP is set by zero98.App from the app's APP_ID, so notice files are named per app.
"""
import fcntl
import os
import socket
import time

APP = "zero98-app"
NOTIFY_DIR = os.path.expanduser("~/.local/state/gh0st/notify")


class Shell:
    def __init__(self):
        self.sock = None
        fd = os.environ.get("GH0ST_SHELL_FD")
        if fd and fd.isdigit():
            try:
                fcntl.fcntl(int(fd), fcntl.F_SETFD, fcntl.FD_CLOEXEC)
                self.sock = socket.socket(fileno=int(fd))
                self.sock.setblocking(False)
                self.send("hello", "5")
            except OSError:
                self.sock = None

    @property
    def present(self):
        return self.sock is not None

    def send(self, *fields):
        if not self.sock:
            return
        try:
            self.sock.send("\t".join(fields).encode(), socket.MSG_NOSIGNAL)
        except OSError:
            pass                                   # shell gone or queue full: carry on

    def fileno(self):
        return self.sock.fileno() if self.sock else None

    def messages(self):
        """Messages waiting from the shell, as lists of fields."""
        out = []
        while self.sock:
            try:
                data = self.sock.recv(8192)
            except (BlockingIOError, InterruptedError):
                break
            except OSError:
                self.sock = None
                break
            if not data:
                self.sock = None
                break
            out.append(data.decode("utf-8", "replace").split("\t"))
        return out

    def awake(self, on):
        self.send("awake", "1" if on else "0")

    def toast(self, text):
        self.send("toast", text)


def post_notice(tag, title, body, actions, tone="warning"):
    """Write a Gh0st notice file (hidden first, then renamed into place)."""
    lines = [f"title={title[:60]}", f"body={body[:1000]}", f"tone={tone}", f"time={int(time.time())}",
             "until=poster"]
    lines += [f"action.{aid}={label}" for aid, label in actions]
    try:
        os.makedirs(NOTIFY_DIR, exist_ok=True)
        tmp = os.path.join(NOTIFY_DIR, f".{APP}.{tag}")
        with open(tmp, "w") as f:
            f.write("\n".join(lines) + "\n")
        os.replace(tmp, os.path.join(NOTIFY_DIR, f"{APP}.{tag}"))
        return True
    except OSError:
        return False


def remove_notice(tag):
    try:
        os.unlink(os.path.join(NOTIFY_DIR, f"{APP}.{tag}"))
    except OSError:
        pass
