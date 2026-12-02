"""Run from a daily scheduler: python -m pulse.jobs"""
from sqlalchemy import select
from .app import daily
from .db import Account, Base, Report, Session, Watch, engine, now
from .ingest import collect
from .sectors import refresh_due

def run():
    Base.metadata.create_all(engine)
    refresh_due()
    with Session() as db:
        for term in db.scalars(select(Watch.term).distinct()).all():
            print(term,collect(db,term))
        for user in db.scalars(select(Account)).all():
            day = now().date().isoformat()
            row = db.scalar(select(Report).filter_by(user_id=user.id,day=day))
            if not row:
                row = Report(user_id=user.id,day=day)
                db.add(row)
            row.payload = daily(db,user,1)
            db.commit()

if __name__=="__main__":
    run()

