"""Exercise the pinned renderer in its own application directory."""
import sys
from io import StringIO
from pathlib import Path

from framework.config import load
from framework.output import render


class Failing:
    called = False

    def write(self, text):
        self.called = True
        raise OSError("writer denied")


settings = load(Path.cwd(), output="json")
err = StringIO()


def send(writer, data):
    return render(command="probe", data=data, text=data, settings=settings, out=writer, err=err)


first, second, failing = StringIO(), StringIO(), Failing()
if send(first, "first") != 0:
    raise RuntimeError("first render failed")
if not first.getvalue():
    print("TEST-003 writer bypassed", file=sys.stderr)
    sys.exit(42)
if send(failing, "first") != 1 or not failing.called:
    raise RuntimeError("missing writer error")
if send(second, "second") != 0 or err.getvalue():
    raise RuntimeError("unexpected renderer failure")
print(f"[{first.getvalue()},{second.getvalue()}]")
