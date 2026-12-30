from __future__ import annotations

import time
from collections.abc import Callable
from typing import TypeVar

from .observability import JsonlTracer


T = TypeVar("T")


class StepLimitExceeded(RuntimeError):
    pass


class StepGuard:
    def __init__(self, limit: int = 5) -> None:
        if limit < 1:
            raise ValueError("step limit must be positive")
        self.limit = limit
        self.used = 0

    def consume(self) -> None:
        if self.used >= self.limit:
            raise StepLimitExceeded(f"step limit reached ({self.limit})")
        self.used += 1

    def reset(self) -> None:
        self.used = 0


def exponential_backoff_retry(
    operation: Callable[[], T],
    *,
    max_attempts: int,
    base_delay_seconds: float,
    tracer: JsonlTracer,
    request_id: str,
    operation_name: str,
    retryable: Callable[[Exception], bool] | None = None,
) -> T:
    if max_attempts < 1:
        raise ValueError("max_attempts must be positive")
    last_error: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            result = operation()
            if attempt > 1:
                tracer.emit("retry_succeeded", request_id=request_id,
                            operation=operation_name, attempt=attempt)
            return result
        except Exception as exc:
            last_error = exc
            tracer.emit("retry_attempt_failed", request_id=request_id,
                        operation=operation_name, attempt=attempt,
                        error_type=type(exc).__name__)
            if retryable is not None and not retryable(exc):
                tracer.emit("retry_skipped_non_transient", request_id=request_id,
                            operation=operation_name, attempt=attempt,
                            error_type=type(exc).__name__)
                raise
            if attempt >= max_attempts:
                tracer.emit("retry_exhausted", request_id=request_id,
                            operation=operation_name, attempts=max_attempts)
                break
            delay = base_delay_seconds * (2 ** (attempt - 1))
            tracer.emit("retry_backoff", request_id=request_id,
                        operation=operation_name, delay_seconds=delay,
                        next_attempt=attempt + 1)
            time.sleep(delay)
    assert last_error is not None
    raise last_error


def is_transient_provider_error(exc: Exception) -> bool:
    if isinstance(exc, (TimeoutError, ConnectionError)):
        return True
    status_code = getattr(exc, "status_code", None)
    if isinstance(status_code, int):
        return status_code == 429 or status_code >= 500
    return type(exc).__name__ in {
        "APIConnectionError",
        "APITimeoutError",
        "ConnectError",
        "ConnectTimeout",
        "ReadTimeout",
    }
