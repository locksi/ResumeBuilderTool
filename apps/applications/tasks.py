from celery import shared_task

from . import engine


@shared_task(acks_late=False, max_retries=0)
def submit_application(application_id: str):
    # Never retried and acknowledged on receipt: a redelivery could submit twice.
    return engine.submit(application_id)


@shared_task
def reconcile_stuck():
    return engine.reconcile_stuck()
