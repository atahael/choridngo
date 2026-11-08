"""Run with python -m backend.workers.worker in a Linux worker container."""
from redis import Redis
from rq import Queue, Worker

from backend.config import Settings


def main():
    settings = Settings()
    settings.ensure_directories()
    connection = Redis.from_url(settings.redis_url, socket_connect_timeout=3)
    worker = Worker([Queue("audio", connection=connection)], connection=connection)
    worker.work(with_scheduler=True)


if __name__ == "__main__":
    main()
