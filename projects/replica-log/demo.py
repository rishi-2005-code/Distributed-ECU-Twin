"""Start real local processes, lose a replica, repair it and lose quorum."""

from contextlib import contextmanager
from pathlib import Path
from subprocess import Popen, PIPE
import sys
from tempfile import TemporaryDirectory

from cluster import Cluster, Unavailable


class Lab:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.children = {}
        self.ports = {}

    def start(self, name):
        if name in self.children:
            raise ValueError("already running")
        # Logical IDs are stable across restarts. Ports are ephemeral.
        child = Popen([sys.executable, str(Path(__file__).with_name("node.py")),
                       str(self.directory / (name + ".sqlite"))], stdout=PIPE, text=True)
        self.children[name] = child
        self.ports[name] = int(child.stdout.readline())

    def stop(self, name):
        child = self.children.pop(name)
        child.terminate()
        try:
            child.wait(timeout=3)
        except TimeoutError:
            child.kill()
            child.wait()
        child.stdout.close()

    def client(self):
        return Cluster(self.ports)


@contextmanager
def lab(names="abc"):
    with TemporaryDirectory() as directory:
        group = Lab(directory)
        try:
            for name in names:
                group.start(name)
            yield group
        finally:
            for name in list(group.children):
                group.stop(name)


if __name__ == "__main__":
    with lab() as group:
        client = group.client()
        group.stop("b")
        print("Write with b down:", client.write("pump-7", 42, 720))
        group.start("b")
        client = group.client()
        print("Read after restart:", client.read("pump-7", 42))
        print("Repeat read:", client.read("pump-7", 42))
        group.stop("a")
        group.stop("c")
        try:
            client.read("pump-7", 42)
        except Unavailable as exc:
            print("With just b up:", exc)
        else:
            raise AssertionError("a single replica must not satisfy a read")
