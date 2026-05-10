"""
retry_handler.py – centralised retry / circuit-breaker utilities.
"""
from __future__ import annotations

import functools
import logging
import random
import time
from typing import Callable, Tuple, Type

logger = logging.getLogger(__name__)


def retry_with_backoff(
    exceptions: Tuple[Type[Exception], ...] = (Exception,),
    max_attempts: int = 3,
    base_delay: float = 0.25,
    max_delay: float = 8.0,
    jitter: bool = True,
):
    """Decorator: retry *func* on transient *exceptions* with exponential back-off."""

    def decorator(func: Callable):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            delay = base_delay
            for attempt in range(1, max_attempts + 1):
                try:
                    return func(*args, **kwargs)
                except exceptions as exc:
                    if attempt == max_attempts:
                        logger.error(
                            "retry_with_backoff | func=%s attempt=%d/%d | giving up | error=%s",
                            func.__qualname__, attempt, max_attempts, exc,
                        )
                        raise
                    sleep = delay + (random.random() * delay if jitter else 0)
                    logger.warning(
                        "retry_with_backoff | func=%s attempt=%d/%d | retrying in %.2fs | error=%s",
                        func.__qualname__, attempt, max_attempts, sleep, exc,
                    )
                    time.sleep(sleep)
                    delay = min(delay * 2, max_delay)

        return wrapper

    return decorator


class CircuitBreaker:
    """Simple closed/open/half-open circuit breaker."""

    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"

    def __init__(
        self,
        failure_threshold: int = 5,
        recovery_timeout: float = 30.0,
        expected_exception: Type[Exception] = Exception,
    ):
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.expected_exception = expected_exception
        self._failures = 0
        self._state = self.CLOSED
        self._opened_at: float | None = None

    def call(self, func: Callable, *args, **kwargs):
        if self._state == self.OPEN:
            if time.monotonic() - self._opened_at >= self.recovery_timeout:
                self._state = self.HALF_OPEN
                logger.info("CircuitBreaker | transitioning to HALF_OPEN")
            else:
                raise RuntimeError("CircuitBreaker is OPEN – downstream unavailable")

        try:
            result = func(*args, **kwargs)
        except self.expected_exception as exc:
            self._failures += 1
            logger.warning("CircuitBreaker | failure %d/%d | %s", self._failures, self.failure_threshold, exc)
            if self._failures >= self.failure_threshold:
                self._state = self.OPEN
