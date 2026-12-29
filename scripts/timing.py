"""Time the HTTP requests of the live checks, with `--timing`.

Each request prints how long it waited for a connection, for the portal's
answer and for the body, and each check how much of its time went to the
portal and how much to our own processing. Paths are shown without IDs:
dates stay, other segments with numbers or long tokens become `<id>`.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
import time
from types import SimpleNamespace

from aiohttp import (
    ClientSession,
    TraceConfig,
    TraceConnectionCreateEndParams,
    TraceConnectionCreateStartParams,
    TraceRequestEndParams,
    TraceRequestExceptionParams,
    TraceRequestRedirectParams,
    TraceRequestStartParams,
    TraceResponseChunkReceivedParams,
)
from yarl import URL

_DATE_SEGMENT = re.compile(r"20\d{6}")
_ID_SEGMENT = re.compile(r".*\d{3}.*|(?=.*\d)[0-9a-fA-F-]{8,}|.{24,}|.*,.*")


def masked_path(url: URL) -> str:
    """Return the path of a URL without IDs; dates stay."""
    return "/".join(
        "<id>"
        if not _DATE_SEGMENT.fullmatch(part) and _ID_SEGMENT.fullmatch(part)
        else part
        for part in url.path.split("/")
    )


@dataclass(slots=True)
class Request:
    """The timing of one request, in `time.perf_counter()` seconds."""

    method: str
    path: str
    start: float
    connect: float = 0.0  # Opening a connection: DNS, TCP and TLS.
    headers: float | None = None  # The status and headers came in.
    done: float | None = None  # The body was read, or the request failed.
    status: int | str = "-"
    size: int = 0
    redirects: int = 0

    @property
    def end(self) -> float:
        """Return when the request was over, as far as known."""
        return self.done or self.headers or self.start

    def line(self) -> str:
        """Return the timing of the request as one line."""
        wait = (self.headers or self.end) - self.start - self.connect
        body = f"{ms(self.done - self.headers)}" if self.done and self.headers else "-"
        hops = f", {self.redirects} redirects" if self.redirects else ""
        return (
            f"  {self.method} {self.path} {self.status}: {ms(self.end - self.start)} "
            f"(connect {ms(self.connect)}, wait {ms(wait)}, body {body}, "
            f"{self.size / 1000:.1f} kB{hops})"
        )


def ms(seconds: float) -> str:
    """Return a duration in milliseconds."""
    return f"{seconds * 1000:.0f} ms"


def busy_time(requests: list[Request], start: float, end: float) -> float:
    """Return how long at least one request ran between `start` and `end`."""
    total = 0.0
    reach = start
    for request in sorted(requests, key=lambda r: r.start):
        first, last = max(request.start, reach), min(request.end, end)
        if last > first:
            total += last - first
            reach = last
    return total


class Timings:
    """Record the requests of a session, and report them per check."""

    def __init__(self) -> None:
        """Start without requests, turned off."""
        self.enabled = False
        self.requests: list[Request] = []

    def session(self) -> ClientSession:
        """Return a session whose requests are timed, when timing is on."""
        configs = [self._trace_config()] if self.enabled else None
        return ClientSession(trace_configs=configs)

    def mark(self) -> tuple[int, float]:
        """Return where a check starts, for `report()`."""
        return len(self.requests), time.perf_counter()

    def report(self, mark: tuple[int, float]) -> None:
        """Print the requests since `mark`, and how the time was spent."""
        if not self.enabled:
            return
        end = time.perf_counter()
        index, start = mark
        requests = self.requests[index:]
        for request in requests:
            print(request.line())
        elapsed = end - start
        portal = busy_time(requests, start, end)
        summed = sum(r.end - r.start for r in requests)
        parallel = f", {ms(summed)} summed" if summed - portal > 0.001 else ""
        print(
            f"  time: {ms(elapsed)}: {len(requests)} requests, "
            f"portal {ms(portal)}{parallel}, own processing {ms(elapsed - portal)}"
        )

    def _trace_config(self) -> TraceConfig:
        config = TraceConfig()

        async def on_start(
            _session: ClientSession,
            context: SimpleNamespace,
            params: TraceRequestStartParams,
        ) -> None:
            context.request = Request(
                params.method, masked_path(params.url), time.perf_counter()
            )
            self.requests.append(context.request)

        async def on_connect_start(
            _session: ClientSession,
            context: SimpleNamespace,
            _params: TraceConnectionCreateStartParams,
        ) -> None:
            context.connect_start = time.perf_counter()

        async def on_connect_end(
            _session: ClientSession,
            context: SimpleNamespace,
            _params: TraceConnectionCreateEndParams,
        ) -> None:
            context.request.connect += time.perf_counter() - context.connect_start

        async def on_redirect(
            _session: ClientSession,
            context: SimpleNamespace,
            _params: TraceRequestRedirectParams,
        ) -> None:
            context.request.redirects += 1

        async def on_end(
            _session: ClientSession,
            context: SimpleNamespace,
            params: TraceRequestEndParams,
        ) -> None:
            context.request.headers = time.perf_counter()
            context.request.status = params.response.status

        async def on_chunk(
            _session: ClientSession,
            context: SimpleNamespace,
            params: TraceResponseChunkReceivedParams,
        ) -> None:
            context.request.done = time.perf_counter()
            context.request.size += len(params.chunk)

        async def on_exception(
            _session: ClientSession,
            context: SimpleNamespace,
            params: TraceRequestExceptionParams,
        ) -> None:
            context.request.done = time.perf_counter()
            context.request.status = type(params.exception).__name__

        config.on_request_start.append(on_start)
        config.on_connection_create_start.append(on_connect_start)
        config.on_connection_create_end.append(on_connect_end)
        config.on_request_redirect.append(on_redirect)
        config.on_request_end.append(on_end)
        config.on_response_chunk_received.append(on_chunk)
        config.on_request_exception.append(on_exception)
        return config


TIMER = Timings()
