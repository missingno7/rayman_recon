"""Process pool over plain stdin/stdout pipes, for the search tools.

The Windows sandbox of a Codex worker refuses the named pipes of concurrent.futures.ProcessPoolExecutor (WinError 5); lanes then used threads and
the whole search ran on one core, or wrote their own adapter. Pool has the same interface (submit, map, with) and works in both places.
Functions are found again in the child by module and name, so they must be defined at module level.
"""
import importlib
import pickle
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def script():
    return Path(getattr(sys.modules['__main__'], '__file__', None) or '').stem


def address(fn):
    return script() if fn.__module__ == '__main__' else fn.__module__, fn.__qualname__


class Pool(ThreadPoolExecutor):
    """One child process per thread."""
    def __init__(self, jobs, initializer=None, initargs=()):
        self.first = initializer and (address(initializer), initargs)
        self.own, self.all = threading.local(), []
        super().__init__(jobs)

    def child(self):
        p = getattr(self.own, 'child', None)
        if p is None or p.poll() is not None:
            p = self.own.child = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), script()],
                                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            self.all.append(p)
            if self.first:
                self.talk(p, *self.first)
        return p

    @staticmethod
    def talk(p, where, args):
        pickle.dump((where, args), p.stdin)
        p.stdin.flush()
        ok, value = pickle.load(p.stdout)
        if not ok:
            raise RuntimeError(value)
        return value

    def ask(self, where, args):
        try:
            return self.talk(self.child(), where, args)
        except (EOFError, BrokenPipeError, OSError) as e:       # the child died: say so, ask a new one once, then give up
            p, self.own.child = self.own.child, None
            print(f'  worker process lost (exit code {p.wait(5)}, {type(e).__name__}), asked again', file=sys.stderr, flush=True)
            return self.talk(self.child(), where, args)

    def submit(self, fn, /, *args):
        return super().submit(self.ask, address(fn), args)

    def __exit__(self, *exc):
        super().__exit__(*exc)
        for p in self.all:
            try:
                p.stdin.close()
            except OSError:         # the child is gone already
                pass
            p.wait()
            p.stdout.close()


def serve():
    out, sys.stdout = sys.stdout.buffer, sys.stderr
    if (Path(__file__).parent/f'{sys.argv[1]}.py').exists():        # objects of the script's own classes arrive as __main__.X
        sys.modules['__main__'] = importlib.import_module(sys.argv[1])
    while True:
        try:
            (module, name), args = pickle.load(sys.stdin.buffer)
        except EOFError:
            return
        try:
            answer = True, getattr(importlib.import_module(module), name)(*args)
        except Exception as e:
            answer = False, repr(e)
        pickle.dump(answer, out)
        out.flush()


if __name__ == '__main__':
    serve()
