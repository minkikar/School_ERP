"""Entry point for the worker container: dramatiq app.worker"""

import logging

from app.jobs import broker

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

__all__ = ["broker"]
