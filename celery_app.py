from celery import Celery

import config

app = Celery("reviewer", broker=config.REDIS_URL, include=["tasks"])

app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    task_ignore_result=True,
    task_acks_late=True,              
    task_reject_on_worker_lost=True,  
    worker_prefetch_multiplier=1,
    task_soft_time_limit=240,
    task_time_limit=300,
    broker_transport_options={"socket_connect_timeout": 2, "socket_timeout": 5},
    task_publish_retry_policy={"max_retries": 1},
)
