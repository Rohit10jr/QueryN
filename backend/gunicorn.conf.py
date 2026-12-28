"""Gunicorn settings, read automatically when gunicorn starts in this directory.

The server must run as ONE worker process. The record of which chats have a
run in progress, and the switch that stops a run, live in the memory of the
process that started the run (core/services/run_registry.py). A second worker
has no copy of that record, so a request that lands on it cannot stop the run
and will not refuse a second run in the same chat.

Use threads, not workers, to serve more requests at once.
"""

MULTIPLE_WORKERS_WARNING = (
    "QueryN is starting with %d gunicorn workers. It must run with one: the stop "
    "button and the one-run-per-chat rule keep their state inside a single "
    "process and will fail at random with more. Use --workers 1 and raise "
    "--threads instead."
)


def when_ready(server):
    """Warn at startup when more than one worker is configured."""
    if server.cfg.workers > 1:
        server.log.warning(MULTIPLE_WORKERS_WARNING, server.cfg.workers)
