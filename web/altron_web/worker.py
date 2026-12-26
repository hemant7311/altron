"""Local V9 worker: durable queue, allowlisted daily publisher feed sync.

Launch only when explicitly enabled. News ingestion is read-only. No social post,
job application, call, WhatsApp message, or email is sent by this worker.
"""
import json
import logging
import os
import signal
import secrets
import time
from datetime import datetime, timezone

from .app import database
from . import task_queue, trending, video_editor, video_dubbing, speech_pipeline, graphics_studio, interviews, voice_notifications, operations

logging.basicConfig(level=logging.INFO)
log = logging.getLogger('altron.worker')
stop = False


def terminate(_signum, _frame):
    global stop
    stop = True


def schedule_daily_research(conn, moment=None):
    """Create one feed sync per publisher after 09:00 IST per local calendar day."""
    moment = moment or datetime.now(timezone.utc)
    local_now = moment.astimezone(trending.LOCAL_TZ)
    if local_now.hour < 9:
        return []
    ids = []
    for key in trending.SOURCES:
        day = local_now.date().isoformat()
        ids.append(task_queue.enqueue(conn, 'research_feed_sync', {'source_key': key},
            priority=-2, unique_key=f'publisher-feed:{key}:{day}'))
    return ids


def run_one():
    """Release SQLite transaction before making slow network requests."""
    with database() as db:
        task = task_queue.claim(db)
    if task is None:
        result = video_editor.process_one(database)
        if result is not None:
            return result
        result=video_dubbing.process_one(database)
        if result is not None:
            return result
        result=speech_pipeline.process_one(database)
        return result if result is not None else graphics_studio.process_one(database)
    try:
        if task['task_type'] == 'research_feed_sync':
            key = json.loads(task['payload'])['source_key']
            if key not in trending.SOURCES:
                raise trending.ResearchError('Publisher not allowlisted')
            raw = trending.fetch_https(trending.SOURCES[key]['url'])
            with database() as db:
                result = trending.import_articles(db,key,raw)
                task_queue.finish(db,task['id'],result=result,lease_token=task['lease_token'])
        else:
            result = task_queue.execute_local(task)
            with database() as db:
                task_queue.finish(db,task['id'],result=result,lease_token=task['lease_token'])
    except Exception as exc:
        log.warning('Task %s failed safely: %s',task['id'],type(exc).__name__)
        with database() as db:
            try:
                task_queue.finish(db,task['id'],error=type(exc).__name__,lease_token=task['lease_token'])
            except ValueError:
                log.warning('Task lease no longer owned; stale result discarded')
    return task['id']


def run(poll_seconds=2):
    signal.signal(signal.SIGINT, terminate)
    signal.signal(signal.SIGTERM, terminate)
    # Interrupted local renders require owner-created replacement job, never auto-retry.
    with database() as conn:
        video_editor.recover_interrupted(conn)
        video_dubbing.recover_interrupted(conn)
        speech_pipeline.recover_interrupted(conn)
        graphics_studio.recover_interrupted(conn)
    worker_id = secrets.token_hex(16)
    with database() as conn:
        operations.heartbeat(conn, worker_id, 'STARTED')
    next_security_cleanup = 0.0
    last_research_day = None
    while not stop:
        try:
            with database() as conn:
                operations.heartbeat(conn, worker_id)
                from . import security_store
                tick = time.monotonic()
                if tick >= next_security_cleanup:
                    security_store.cleanup(conn)
                    operations.prune(conn)
                    next_security_cleanup = tick + 600  # at most once every 10 min
                moment = datetime.now(timezone.utc).astimezone(trending.LOCAL_TZ)
                # Schedule daily sources once per local day per worker; dedup keys
                # still provide cross-process persistence/restart protection.
                if moment.hour >= 9 and last_research_day != moment.date():
                    schedule_daily_research(conn)
                    last_research_day = moment.date()
                interviews.poll_reminders(conn)  # Dashboard-only flags; no email, SMS or WhatsApp.
                voice_notifications.sync(conn)  # Local inbox only; never delivers externally.
            result = run_one()
            if result is None:
                time.sleep(poll_seconds)
            else:
                log.info('Processed local task %s',result)
        except Exception:
            log.exception('Worker iteration failed')
            time.sleep(poll_seconds)

    with database() as conn:
        operations.heartbeat(conn, worker_id, 'STOPPED')


if __name__ == '__main__':
    if os.environ.get('ALTRON_WORKER_ENABLED') != '1':
        raise SystemExit('Explicitly set ALTRON_WORKER_ENABLED=1 to run local queue worker')
    run()
