"""Bound subprocess output and lifetime for packaged-consumer qualification.

Each invocation owns a new process group. Output limits apply independently
on stdout and stderr, including bytes read while a descendant holds a pipe.
Only this helper's process group is terminated on a limit or collection error.
"""

from __future__ import annotations

import os
import selectors
import signal
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ProcessLimits:
    """Configure output retention, execution and cleanup limits.

    Parameters
    ----------
    output_bytes : int, default=262144
        Maximum bytes retained independently from stdout and stderr. Reading
        beyond this limit fails collection and terminates the owned process.
    timeout_seconds : float, default=14400
        Deadline covering process execution and draining both output pipes.
    cleanup_seconds : float, default=5
        Time allowed to reap the immediate child after terminating its group.

    Attributes
    ----------
    output_bytes : int
        Per-stream retained-byte limit.
    timeout_seconds : float
        Execution and pipe-drain deadline in seconds.
    cleanup_seconds : float
        Child cleanup deadline in seconds.
    """

    output_bytes: int = 256 * 1024
    timeout_seconds: float = 4 * 60 * 60
    cleanup_seconds: float = 5


@dataclass(frozen=True)
class ProcessRequest:
    """Describe a command and the context in which it runs.

    Parameters
    ----------
    argv : list[str]
        Executable followed by its arguments.
    cwd : pathlib.Path
        Child process working directory.
    env : dict[str, str]
        Complete child environment. The caller retains ownership of this map.

    Attributes
    ----------
    argv : list[str]
        Command argument vector.
    cwd : pathlib.Path
        Working directory for the process.
    env : dict[str, str]
        Environment supplied to the process.
    """

    argv: list[str]
    cwd: Path
    env: dict[str, str]


@dataclass(frozen=True)
class ProcessOutput:
    """Return a completed command and any collection failure.

    Parameters
    ----------
    completed : subprocess.CompletedProcess[str]
        Exit status and retained, UTF-8-decoded stdout and stderr.
    failure : str or None, default=None
        Limit, timeout or read failure. A non-``None`` value means the caller
        must reject the command even when its exit status is zero.

    Attributes
    ----------
    completed : subprocess.CompletedProcess[str]
        Completed process result with each output stream bounded separately.
    failure : str or None
        Reason collection did not finish normally, if any.
    """

    completed: subprocess.CompletedProcess[str]
    failure: str | None = None


def _terminate(process: subprocess.Popen[bytes], cleanup_seconds: float) -> None:
    """Kill the owned process group and reap its immediate child promptly."""
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    process.wait(timeout=cleanup_seconds)


@dataclass(frozen=True)
class _PipeCollector:
    """Bind the byte cap and reader to one process's output buffers."""

    buffers: list[bytearray]
    limit: int
    read: Callable[[int, int], bytes]

    def read_ready(
        self, selector: selectors.BaseSelector, remaining: float
    ) -> str | None:
        """Retain available bytes from ready pipes and reject any overflow."""
        for key, _ in selector.select(timeout=remaining):
            chunk = self.read(key.fd, 64 * 1024)
            if not chunk:
                selector.unregister(key.fileobj)
                continue
            buffer = self.buffers[key.data]
            available = self.limit - len(buffer)
            buffer.extend(chunk[:available])
            if len(chunk) > available:
                stream = ("stdout", "stderr")[key.data]
                return f"{stream} exceeded {self.limit} bytes"
        return None


def _register_pipes(
    process: subprocess.Popen[bytes], selector: selectors.BaseSelector
) -> None:
    """Register both nonblocking streams with their buffer indices."""
    for index, pipe in enumerate((process.stdout, process.stderr)):
        if pipe is None:
            raise RuntimeError("collector requires both output pipes")
        os.set_blocking(pipe.fileno(), False)
        selector.register(pipe, selectors.EVENT_READ, index)


def _drain(
    process: subprocess.Popen[bytes],
    limits: ProcessLimits,
    buffers: list[bytearray],
    read: Callable[[int, int], bytes],
) -> str | None:
    """Drain both pipes concurrently until EOF, a byte limit or the deadline."""
    collector = _PipeCollector(buffers, limits.output_bytes, read)
    deadline = time.monotonic() + limits.timeout_seconds
    with selectors.DefaultSelector() as selector:
        _register_pipes(process, selector)
        while selector.get_map():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return "subprocess deadline exceeded while draining output"
            failure = collector.read_ready(selector, remaining)
            if failure is not None:
                return failure
    try:
        process.wait(timeout=max(0, deadline - time.monotonic()))
    except subprocess.TimeoutExpired:
        return "subprocess deadline exceeded after output closed"
    return None


def _cleanup(
    process: subprocess.Popen[bytes], limits: ProcessLimits, failure: str | None
) -> str | None:
    """Close both pipes and reap the child, retaining any cleanup failure."""
    try:
        if failure is not None or process.poll() is None:
            try:
                _terminate(process, limits.cleanup_seconds)
            except subprocess.TimeoutExpired:
                failure = "owned subprocess did not exit within cleanup deadline"
    finally:
        for pipe in filter(None, (process.stdout, process.stderr)):
            pipe.close()
    return failure


def run_bounded(
    request: ProcessRequest,
    limits: ProcessLimits = ProcessLimits(),
    *,
    read: Callable[[int, int], bytes] = os.read,
) -> ProcessOutput:
    """Run a command while bounding each output stream and its lifetime.

    Both pipes are drained concurrently. The process receives its own session,
    so overflow, read failure or deadline expiry terminates only its process
    group. Cleanup closes both pipes and reaps the direct child within the
    configured cleanup deadline.

    Parameters
    ----------
    request : ProcessRequest
        Command, working directory and complete child environment.
    limits : ProcessLimits, default=ProcessLimits()
        Per-stream byte cap and execution and cleanup deadlines.
    read : callable, default=os.read
        Non-blocking pipe reader accepting a descriptor and byte count.

    Returns
    -------
    ProcessOutput
        Completed process and bounded decoded output. ``failure`` is set when
        collection overflows, times out or encounters a pipe read error.

    Raises
    ------
    ValueError
        If a byte limit or deadline is not positive.
    OSError
        If the operating system cannot start the process.

    Examples
    --------
    >>> request = ProcessRequest(["printf", "ready"], Path("."), {})
    >>> output = run_bounded(request, ProcessLimits(timeout_seconds=2))
    >>> (output.completed.stdout, output.failure)
    ('ready', None)
    """
    if limits.output_bytes < 1 or min(limits.timeout_seconds, limits.cleanup_seconds) <= 0:
        raise ValueError("process limits must be positive")
    process = subprocess.Popen(
        request.argv,
        cwd=request.cwd,
        env=request.env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    )
    buffers = [bytearray(), bytearray()]
    failure = None
    try:
        failure = _drain(process, limits, buffers, read)
    except (OSError, ValueError) as error:
        failure = f"output collection failed: {error}"
    finally:
        failure = _cleanup(process, limits, failure)
    completed = subprocess.CompletedProcess(
        request.argv,
        process.returncode if process.returncode is not None else -signal.SIGKILL,
        *(bytes(buffer).decode("utf-8", errors="replace") for buffer in buffers),
    )
    return ProcessOutput(completed, failure)
