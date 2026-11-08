"""Periodic retention on the same persistent volume as API and worker."""
import logging
import signal
import threading
from backend.services.retention import cleanup

def main():
    stop=threading.Event()
    def shutdown(signum,frame):stop.set()
    signal.signal(signal.SIGTERM,shutdown);signal.signal(signal.SIGINT,shutdown)
    while not stop.is_set():
        try:logging.info("retention_result %s",cleanup())
        except Exception:logging.exception("Retention failed; will retry on next scheduled pass")
        stop.wait(3600)
if __name__=="__main__":
    logging.basicConfig(level=logging.INFO)
    main()
