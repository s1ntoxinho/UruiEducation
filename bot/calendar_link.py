"""A time-limited Telegram grant lets Expo read and add events for one linked child."""
import hashlib
import re
import secrets
import time
from datetime import date

SCHEMA = """
CREATE TABLE IF NOT EXISTS calendar_grants(
 digest TEXT PRIMARY KEY, actor INTEGER NOT NULL, child INTEGER NOT NULL, expires INTEGER NOT NULL, UNIQUE(actor,child));
CREATE TABLE IF NOT EXISTS app_event_keys(
 actor INTEGER NOT NULL, child INTEGER NOT NULL, client_key TEXT NOT NULL, event INTEGER NOT NULL, icon TEXT,
 PRIMARY KEY(actor,child,client_key));
"""

def issue(db, actor, child):
    token = secrets.token_urlsafe(24)
    db.execute("DELETE FROM calendar_grants WHERE expires<=? OR (actor=? AND child=?)",(int(time.time()),actor,child))
    db.execute("INSERT INTO calendar_grants VALUES (?,?,?,?)",
               (hashlib.sha256(token.encode()).hexdigest(),actor,child,int(time.time())+3600))
    return token


def calendar_grant(db, token):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{32}",token):
        raise PermissionError()
    grant = db.execute("""SELECT g.actor,g.child,p.parent_id FROM calendar_grants g JOIN profiles p ON p.chat_id=g.child
            WHERE digest=? AND expires>? AND p.role='child' AND g.actor IN (p.chat_id,p.parent_id)""",
            (hashlib.sha256(token.encode()).hexdigest(),int(time.time()))).fetchone()
    if grant is None:
        raise PermissionError()
    return grant


def calendar_exchange(db, token, data):
    actor, child, family = calendar_grant(db, token)
    if data.get("action") == "add":
        event = data.get("event")
        if not isinstance(event,dict):
            raise ValueError()
        name, stamp, when, key = (event.get(k) for k in ("title","date","time","id"))
        source, icon = event.get("source"), event.get("icon")
        if not all(isinstance(x,str) for x in (name,stamp,when,key)) or not 1<=len(name.strip())<=100:
            raise ValueError()
        if source not in ("family","school") or not re.fullmatch(r"[0-9a-zA-Z-]{1,60}",key):
            raise ValueError()
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}",stamp) or date.fromisoformat(stamp).isoformat()!=stamp:
            raise ValueError()
        if not (event.get("allDay") is True and when=="") and not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d",when):
            raise ValueError()
        if icon is not None and (not isinstance(icon,str) or len(icon)>8):
            raise ValueError()
        if not db.execute("SELECT event FROM app_event_keys WHERE actor=? AND child=? AND client_key=?", (actor,child,key)).fetchone():
            eid = db.execute("""INSERT INTO planner_events(child,family,calendar,author,day,clock,title)
                     VALUES (?,?,?,?,?,?,?) RETURNING id""",(child,family,"семья" if source=="family" else "школа",
                     actor,stamp,when,name.strip())).fetchone()[0]
            db.execute("INSERT INTO app_event_keys VALUES (?,?,?,?,?)",(actor,child,key,eid,icon))
    elif data.get("action") != "list":
        raise ValueError()
    rows = db.execute("""SELECT e.*,k.icon FROM planner_events e LEFT JOIN app_event_keys k ON k.event=e.id
            WHERE e.family=? AND (e.child=? OR e.calendar='семья') ORDER BY e.day,e.clock,e.id""",(family,child))
    return {"events":[dict(id=str(r["id"]),title=r["title"],date=r["day"],time=r["clock"],
                        allDay=not r["clock"],icon=r["icon"],source="family" if r["calendar"]=="семья" else "school",
                        detail=f"Telegram · {r['calendar']} · №{r['id']}") for r in rows]}

