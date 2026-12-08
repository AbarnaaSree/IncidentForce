import os
import tempfile

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models import Website, WebsiteCheck


def test_tables_registered():
    assert "websites" in Base.metadata.tables
    assert "website_checks" in Base.metadata.tables


def test_website_persistence():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    w = Website(name="Example", url="https://example.com")
    db.add(w)
    db.commit()
    assert w.id is not None
    c = WebsiteCheck(website_id=w.id, available=True, status_code=200, response_time_ms=10)
    db.add(c)
    db.commit()
    assert c.id is not None
    db.close()
    engine.dispose()
    os.remove(path)
