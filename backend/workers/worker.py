"""Run with python -m backend.workers.worker in a Linux worker container."""
from redis import Redis
from rq import Queue, Worker

from backend.config import Settings

# Idle RQ workers block for worker_ttl - 15 seconds between heartbeats. Keep
# that interval below readiness's 120-second freshness window; the RQ default
# (420 seconds) makes a healthy, idle production worker appear unavailable.
WORKER_TTL_SECONDS = 90


def main():
    settings = Settings()
    settings.ensure_directories()
    connection = Redis.from_url(settings.redis_url, socket_connect_timeout=3)
    worker = Worker([Queue("audio", connection=connection)], connection=connection,
                    worker_ttl=WORKER_TTL_SECONDS)
    worker.work(with_scheduler=True)


if __name__ == "__main__":
    main()
