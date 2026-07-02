from sqlalchemy import Column, Integer, String, Boolean, ForeignKey, DateTime
from sqlalchemy.orm import relationship
from datetime import datetime, timezone
from database import Base

class Candidate(Base):
    __tablename__ = "candidates"

    id = Column(Integer, primary_key=True, index=True)
    job_id = Column(String, index=True)
    name = Column(String)
    email = Column(String, unique=True, index=True)
    rank_score = Column(Integer, default=0)
    enriched = Column(Boolean, default=False)

class Invite(Base):
    __tablename__ = "invites"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, index=True)
    job_id = Column(String, index=True)
    invite_sent = Column(Integer, default=1)
    marked_not_interested = Column(Integer, default=0)
    marked_applied = Column(Integer, default=0)
    status = Column(String, default="sent") # pending, sent, applied, not_interested
    sent_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    follow_up_count = Column(Integer, default=0)

    email_logs = relationship("EmailLog", back_populates="invite")

class EmailLog(Base):
    __tablename__ = "email_logs"

    id = Column(Integer, primary_key=True, index=True)
    invite_id = Column(Integer, ForeignKey("invites.id"))
    recipient = Column(String)
    subject = Column(String)
    body = Column(String)
    sent_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    type = Column(String) # initial, follow_up

    invite = relationship("Invite", back_populates="email_logs")
