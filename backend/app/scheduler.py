"""Entry point for the scheduler container. It only puts messages on the queue; the worker does the work.

Times are Indian Standard Time.
"""

import logging

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from app import jobs

ZONE = "Asia/Kolkata"


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("apscheduler.executors.default").setLevel(logging.WARNING)
    scheduler = BlockingScheduler(timezone=ZONE, job_defaults={"coalesce": True, "max_instances": 1, "misfire_grace_time": 3600})
    scheduler.add_job(jobs.every_minute.send, CronTrigger(minute="*", timezone=ZONE), id="every-minute")
    scheduler.add_job(jobs.retry_deliveries.send, CronTrigger(minute="*/5", timezone=ZONE), id="retry-deliveries")
    scheduler.add_job(jobs.nightly.send, CronTrigger(hour=1, minute=30, timezone=ZONE), id="nightly")
    logging.getLogger("satrika.scheduler").info("Scheduler started with %d jobs", len(scheduler.get_jobs()))
    scheduler.start()


if __name__ == "__main__":
    main()
