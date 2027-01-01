"""Starting and stopping the real worker process.

The worker is one process with no children: in a virtual environment `multiprocessing` starts the
real interpreter itself, not the redirector that would start it as a child. So ending that process
ends the worker. (`taskkill /T` did the same in about five seconds, and closing the app waited.)
"""

import multiprocessing
from typing import Any, Protocol

from backend.ml.worker.main import worker_entry

KILL_WAIT = 30.0  # seconds; a killed process ends at once, this only stops a hang


class WorkerConnection(Protocol):
    """The parent's end of the pipe (a `multiprocessing` Connection is one; its class differs
    between Windows and POSIX)."""

    def send(self, obj: Any, /) -> None: ...

    def recv(self) -> Any: ...

    def poll(self, timeout: float | None = 0.0, /) -> bool: ...

    def close(self) -> None: ...


class WorkerHandle(Protocol):
    """What the supervisor needs of a worker process, however it was made."""

    @property
    def connection(self) -> WorkerConnection: ...

    def is_alive(self) -> bool: ...

    def kill(self) -> None: ...


class ProcessWorker:
    """A worker running in its own process, reached over a pipe."""

    def __init__(self, factory_path: str, config: str | None = None) -> None:
        context = multiprocessing.get_context("spawn")
        self.connection, child_end = context.Pipe()
        self._process = context.Process(
            target=worker_entry, args=(child_end, factory_path, config), daemon=True
        )
        self._process.start()
        # The child holds its own copy; keeping this one would hide the child's death from the
        # parent on POSIX (the pipe would never read as closed). Windows pipes break either way, so
        # no test here can tell.
        child_end.close()

    @property
    def pid(self) -> int | None:
        return self._process.pid

    def is_alive(self) -> bool:
        return self._process.is_alive()

    def kill(self) -> None:
        self._process.kill()
        # It ends a moment later: wait for it, and never report a worker that is still alive as
        # gone, so no second worker is started beside it (#221).
        self._process.join(KILL_WAIT)
        if self._process.is_alive():
            raise OSError(f"the worker process {self._process.pid} did not end")
        self.connection.close()
