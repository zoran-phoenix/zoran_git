import logging
import signal
from threading import Event

from app.jobs import run_one


def main():
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    stop = Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    while not stop.is_set():
        if not run_one():
            stop.wait(2)


if __name__ == '__main__':
    main()
