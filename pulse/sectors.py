"""Refresh the dashboard's shared sector feeds independently of user activity."""
import logging
from datetime import timedelta, timezone
from itertools import islice
from threading import Event
from sqlalchemy import text
import httpx
from .db import Session, SectorRefresh, now
from .ingest import feed, registry, store_record, timestamp

log = logging.getLogger(__name__)
IST = timezone(timedelta(hours=5, minutes=30))

def refresh_sector(db, client, sector, clock, force=False):
    topic = sector["topic"]
    if db.get_bind().dialect.name == "postgresql":
        locked = db.scalar(text("select pg_try_advisory_xact_lock(71003, hashtext(:topic))"), {"topic":topic})
        if not locked:
            return
    state = db.get(SectorRefresh, topic)
    if state and not force:
        if state.succeeded and timestamp(state.succeeded).astimezone(IST).date() == clock.astimezone(IST).date():
            return
        if clock - timestamp(state.attempted) < timedelta(hours=1):
            return
    elif state is None:
        state = SectorRefresh(topic=topic)
        db.add(state)
    state.attempted = clock
    try:
        with db.begin_nested():
            valid = 0
            for raw in islice(feed(client, {"url":sector["feed"],"kind":"Official Agency"}), 20):
                raw["details"]["sectors"] = [topic]
                try:
                    with db.begin_nested():
                        store_record(db, raw)
                    valid += 1
                except (TypeError, ValueError):
                    continue
            if not valid:
                raise ValueError("Feed contained no usable dated records")
        state.succeeded, state.error = clock, None
    except Exception as error:
        log.exception("Daily sector refresh failed for %s", topic)
        state.error = str(error)[:500]
    db.commit()

def refresh_due(stop=None, force=False):
    with httpx.Client(timeout=20, follow_redirects=True, headers={"User-Agent":"MorningPulse/1.0 RSS reader"}) as client:
        for sector in registry("sectors"):
            if stop and stop.is_set():
                return
            with Session() as db:
                refresh_sector(db, client, sector, now(), force=force)

def worker(stop: Event):
    while not stop.is_set():
        try:
            refresh_due(stop)
        except Exception:
            log.exception("Daily sector update interrupted")
        stop.wait(60)
