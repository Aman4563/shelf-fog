"""Run something in a process of its own, which shares nothing with this one."""

import multiprocessing
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor


def run_apart[T](work: Callable[..., T], *given: object) -> T:
    with ProcessPoolExecutor(1, multiprocessing.get_context("spawn")) as pool:
        return pool.submit(work, *given).result()
