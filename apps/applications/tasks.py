from celery import shared_task

from apps.candidates.models import Candidate

from . import engine


@shared_task(acks_late=False, max_retries=0)
def submit_application(application_id: str):
    # Never retried and acknowledged on receipt: a redelivery could submit twice.
    return engine.submit(application_id)


@shared_task
def reconcile_stuck():
    engine.requeue_waiting()
    return engine.reconcile_stuck()


@shared_task
def auto_prepare():
    return sum(engine.auto_prepare(c) for c in Candidate.objects.filter(policy__auto_prepare=True))
