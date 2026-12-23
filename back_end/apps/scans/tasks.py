import logging
import threading

from celery import shared_task
from django.conf import settings
from django.db import close_old_connections

logger = logging.getLogger("apps.scans")


@shared_task(bind=True, acks_late=True, soft_time_limit=150, time_limit=180)
def run_scan(self, scan_id: str):
    from apps.pipeline.services.orchestrator import run_pipeline

    run_pipeline(scan_id)


def dispatch_scan(scan_id: str) -> None:
    if settings.CELERY_TASK_ALWAYS_EAGER and not settings.EAGER_RUNS_INLINE:
        def _run():
            close_old_connections()
            try:
                run_scan.run(scan_id)
            except Exception:
                logger.exception("Background scan failed: %s", scan_id)
            finally:
                close_old_connections()

        threading.Thread(target=_run, args=(), daemon=True).start()
    else:
        run_scan.delay(scan_id)
