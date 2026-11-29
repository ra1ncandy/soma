"""Running a job with retries and timing."""
from opskit.helpers import RetryError, Timer, human_duration, retry


def run_job(name, fn, attempts=3):
    """Returns a dict: name, ok, result, seconds (from a Timer), took (human text), attempts_used."""
    calls = []

    def attempt():
        calls.append(1)
        return fn()

    with Timer() as t:
        try:
            result, ok = retry(attempt, attempts=attempts, base=0.01), True
        except RetryError:
            result, ok = None, False
    return {"name": name, "ok": ok, "result": result, "seconds": t.elapsed,
            "took": human_duration(t.elapsed), "attempts_used": len(calls)}
