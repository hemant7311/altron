"""V20 private interview scheduling, Google Calendar verification and local reminders.

No automatic calendar modification, recruiter reply or invitation sending.
Only explicit owner consent can invoke Google Calendar; ambiguous writes are not retried.
Calendar tokens are passed in memory and never persisted to SQLite.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import communications


class InterviewError(ValueError):
    pass


def utcnow():
    return datetime.now(timezone.utc)


def stamp():
    return utcnow().isoformat()


def text(value, label, maxlen, required=True):
    if not isinstance(value, str) or len(value) > maxlen or any(ord(c) < 32 and c not in '\n\t' for c in value):
        raise InterviewError(f'Invalid {label}')
    value = value.strip()
    if required and not value:
        raise InterviewError(f'{label} required')
    return value


def utc_datetime(iso, tz_name, label):
    raw = text(iso, label, 48)
    try:
        dt = datetime.fromisoformat(raw.replace('Z', '+00:00'))
        zone = ZoneInfo(tz_name)
    except (ValueError, ZoneInfoNotFoundError, TypeError):
        raise InterviewError(f'Invalid {label} or time zone') from None
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise InterviewError('Date/time requires an explicit UTC offset')
    utc = dt.astimezone(timezone.utc)
    if dt.utcoffset() != utc.astimezone(zone).utcoffset():
        raise InterviewError('Date/time offset does not match selected time zone')
    return utc


def time_range(start_at, end_at, tz_name):
    tz_name = text(tz_name, 'time zone', 70)
    if len(tz_name) > 70 or '..' in tz_name:
        raise InterviewError('Invalid time zone')
    start = utc_datetime(start_at, tz_name, 'start time')
    end = utc_datetime(end_at, tz_name, 'end time')
    if start <= utcnow() + timedelta(minutes=2):
        raise InterviewError('Interview must start in the future')
    if start > utcnow() + timedelta(days=730):
        raise InterviewError('Interview is too far in the future')
    if not timedelta(minutes=15) <= end - start <= timedelta(hours=4):
        raise InterviewError('Interview duration must be 15 minutes to 4 hours')
    return start.isoformat(), end.isoformat(), tz_name


def _meeting_link(url):
    url = text(url, 'meeting link', 1500, False)
    if not url:
        return ''
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or any(c in url for c in '\r\n\\'):
        raise InterviewError('Meeting link must be a valid HTTPS URL')
    return url


def install(db: sqlite3.Connection):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS interview_requests (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          source_message_id INTEGER UNIQUE,
          company TEXT NOT NULL, title TEXT NOT NULL, contact TEXT NOT NULL,
          start_at TEXT NOT NULL, end_at TEXT NOT NULL, time_zone TEXT NOT NULL,
          meeting_url TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '',
          state TEXT NOT NULL CHECK(state IN ('DRAFT','APPROVED','SYNCING','GOOGLE_CONFIRMED','OUTCOME_UNKNOWN','CANCELLED')),
          approval_digest TEXT, approved_at TEXT, calendar_event_id TEXT,
          created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
          FOREIGN KEY(source_message_id) REFERENCES communication_messages(id));
        CREATE TABLE IF NOT EXISTS interview_reminders (
          id INTEGER PRIMARY KEY AUTOINCREMENT, interview_id INTEGER NOT NULL,
          offset_minutes INTEGER NOT NULL, due_at TEXT NOT NULL,
          state TEXT NOT NULL CHECK(state IN ('PENDING','DUE','ACKNOWLEDGED','CANCELLED')),
          UNIQUE(interview_id,offset_minutes),
          FOREIGN KEY(interview_id) REFERENCES interview_requests(id));
        CREATE TABLE IF NOT EXISTS interview_audit (
          id INTEGER PRIMARY KEY AUTOINCREMENT, interview_id INTEGER NOT NULL,
          event TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS idx_interview_start ON interview_requests(start_at);
        CREATE INDEX IF NOT EXISTS idx_interview_reminders ON interview_reminders(due_at,state);
    ''')


def event(db, interview_id, kind, note=''):
    db.execute('INSERT INTO interview_audit(interview_id,event,note,created_at) VALUES(?,?,?,?)',
               (interview_id, kind, note[:250], stamp()))


def detail(db, interview_id):
    row = db.execute('SELECT * FROM interview_requests WHERE id=?', (interview_id,)).fetchone()
    if not row:
        raise InterviewError('Interview request not found')
    return dict(row)


def list_interviews(db):
    return [dict(r) for r in db.execute('SELECT * FROM interview_requests ORDER BY start_at ASC LIMIT 250')]


def check_sender(db, source_message_id):
    if source_message_id is None:
        return None
    try:
        msg = communications.get_message(db, source_message_id)
    except communications.CommunicationError:
        raise InterviewError('Source message not found') from None
    if msg['decision'] != 'APPROVAL_REQUIRED' or msg['category'] != 'recruiter':
        raise InterviewError('Interview source must be an unprotected recruiter message')
    return msg


def create(db, *, company, title, contact, start_at, end_at, time_zone='Asia/Kolkata',
           meeting_url='', notes='', source_message_id=None):
    company = text(company, 'company', 150)
    title = text(title, 'interview title', 180)
    contact = text(contact, 'recruiter contact', 254)
    notes = text(notes, 'notes', 1500, False)
    meeting_url = _meeting_link(meeting_url)
    start_at, end_at, time_zone = time_range(start_at, end_at, time_zone)
    check_sender(db, source_message_id)
    if source_message_id is not None and db.execute('SELECT 1 FROM interview_requests WHERE source_message_id=?',
                                                    (source_message_id,)).fetchone():
        raise InterviewError('Interview for this imported message already exists')
    cur = db.execute('''INSERT INTO interview_requests
        (source_message_id,company,title,contact,start_at,end_at,time_zone,meeting_url,notes,state,created_at,updated_at)
        VALUES(?,?,?,?,?,?,?,?,?,'DRAFT',?,?)''',
        (source_message_id, company, title, contact, start_at, end_at, time_zone, meeting_url, notes, stamp(), stamp()))
    event(db, cur.lastrowid, 'DRAFT_CREATED', 'Awaiting owner approval; no calendar event created')
    return detail(db, cur.lastrowid)


def reschedule(db, interview_id, *, start_at, end_at, time_zone='Asia/Kolkata'):
    """A local time change invalidates consent. Never changes a remote Google event."""
    row=detail(db,interview_id)
    if row['state'] not in ('DRAFT','APPROVED'):
        raise InterviewError('Cannot reschedule a synced/uncertain Google event locally; reconcile with Google Calendar')
    check_sender(db,row['source_message_id'])
    start_at,end_at,time_zone=time_range(start_at,end_at,time_zone)
    if row['start_at']==start_at and row['end_at']==end_at and row['time_zone']==time_zone:
        raise InterviewError('Interview time is unchanged')
    db.execute("""UPDATE interview_requests SET start_at=?,end_at=?,time_zone=?,state='DRAFT',
         approval_digest=NULL,approved_at=NULL,updated_at=? WHERE id=?""",
         (start_at,end_at,time_zone,stamp(),interview_id))
    db.execute("UPDATE interview_reminders SET state='CANCELLED' WHERE interview_id=? AND state IN ('PENDING','DUE')",
               (interview_id,))
    db.execute('DELETE FROM interview_reminders WHERE interview_id=?', (interview_id,))
    event(db,interview_id,'RESCHEDULED_REAPPROVAL_REQUIRED','Old local consent revoked; no provider event changed')
    return detail(db,interview_id)


def _fingerprint(row):
    fields = ('source_message_id','company','title','contact','start_at','end_at','time_zone','meeting_url','notes')
    raw = json.dumps({k: row[k] for k in fields}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def conflicts(db, start_at, end_at, exclude=None):
    return [dict(r) for r in db.execute('''SELECT id,company,title,start_at,end_at,state
        FROM interview_requests WHERE state IN ('APPROVED','SYNCING','GOOGLE_CONFIRMED','OUTCOME_UNKNOWN')
        AND start_at < ? AND end_at > ? AND id != ? ORDER BY start_at''',
        (end_at, start_at, -1 if exclude is None else exclude))]


def availability(db, interview_id):
    row=detail(db,interview_id)
    colliding=conflicts(db,row['start_at'],row['end_at'],interview_id)
    return {'interview_id': interview_id, 'local_busy': bool(colliding), 'conflicts': colliding,
            'source': 'LOCAL_ONLY', 'google_checked': False}


def approve(db, interview_id, *, owner_approved=False, date_checked=False, contact_checked=False):
    if not all((owner_approved,date_checked,contact_checked)):
        raise InterviewError('Owner must confirm interview, date/time and company/contact')
    row=detail(db,interview_id)
    if row['state'] != 'DRAFT':
        raise InterviewError('Only a new draft can be approved')
    check_sender(db,row['source_message_id'])
    if datetime.fromisoformat(row['start_at']) <= utcnow()+timedelta(minutes=2):
        raise InterviewError('Interview start time has passed')
    if conflicts(db,row['start_at'],row['end_at'],interview_id):
        raise InterviewError('Another approved interview overlaps this time')
    db.execute('''UPDATE interview_requests SET state='APPROVED',approval_digest=?,approved_at=?,updated_at=?
                  WHERE id=? AND state='DRAFT' ''', (_fingerprint(row),stamp(),stamp(),interview_id))
    # Reminders are local dashboard flags, never SMS/WhatsApp/email notifications.
    for minutes in (1440,60,15):
        due=datetime.fromisoformat(row['start_at'])-timedelta(minutes=minutes)
        if due > utcnow():
            db.execute('''INSERT OR IGNORE INTO interview_reminders(interview_id,offset_minutes,due_at,state)
                VALUES(?,?,?,'PENDING')''',(interview_id,minutes,due.isoformat()))
    event(db,interview_id,'APPROVED_LOCALLY','No Google Calendar event or recruiter invitation created')
    return detail(db,interview_id)


def cancel(db, interview_id):
    row=detail(db,interview_id)
    if row['state'] not in ('DRAFT','APPROVED'):
        raise InterviewError('Cannot cancel an attempted/confirmed Google event locally; reconcile with Google Calendar')
    db.execute('''UPDATE interview_requests SET state='CANCELLED',approval_digest=NULL,updated_at=? WHERE id=?''',
               (stamp(),interview_id))
    db.execute('''UPDATE interview_reminders SET state='CANCELLED' WHERE interview_id=? AND state IN ('PENDING','DUE')''',
               (interview_id,))
    event(db,interview_id,'CANCELLED','Local request cancelled; no provider action')
    return detail(db,interview_id)


def history(db, interview_id):
    detail(db,interview_id)
    return [dict(r) for r in db.execute('SELECT event,note,created_at FROM interview_audit WHERE interview_id=? ORDER BY id', (interview_id,))]


def list_reminders(db):
    return [dict(r) for r in db.execute('''SELECT r.id,r.interview_id,r.offset_minutes,r.due_at,r.state,
        i.company,i.title,i.start_at FROM interview_reminders r JOIN interview_requests i ON i.id=r.interview_id
        ORDER BY r.due_at DESC LIMIT 250''')]


def poll_reminders(db, at=None):
    moment=(at or utcnow()).isoformat()
    cur=db.execute('''UPDATE interview_reminders SET state='DUE' WHERE state='PENDING' AND due_at<=?
        AND interview_id IN (SELECT id FROM interview_requests WHERE state IN ('APPROVED','GOOGLE_CONFIRMED'))''',
        (moment,))
    return cur.rowcount


def acknowledge_reminder(db, reminder_id):
    changed=db.execute('''UPDATE interview_reminders SET state='ACKNOWLEDGED'
        WHERE id=? AND state='DUE' ''', (reminder_id,))
    if not changed.rowcount:
        raise InterviewError('Only due reminders may be acknowledged')
    return {'id':reminder_id,'state':'ACKNOWLEDGED','external_notification':False}


def capabilities():
    return {'google_connected':bool(os.environ.get('ALTRON_GOOGLE_CALENDAR_ACCESS_TOKEN','')),
            'google_calendar_configured': bool(os.environ.get('ALTRON_GOOGLE_CALENDAR_ID','')),
            'remote_sync_supported':True,'local_reminders':True,
            'external_invites_enabled':False,'outbound_recruiter_messages_enabled':False}


class GoogleCalendarClient:
    """Minimal official Calendar v3 adapter. No local credentials storage or attendee invites.

    transport(method,path,payload,token) injection enables deterministic offline tests.
    """
    def __init__(self, token, calendar_id='primary', transport=None):
        if not token or not isinstance(token,str) or '\n' in token:
            raise InterviewError('Google OAuth access token not configured')
        if not calendar_id or len(calendar_id)>254 or any(c in calendar_id for c in '/?\\\r\n'):
            raise InterviewError('Invalid Google calendar ID')
        self.token=token
        self.calendar_id=calendar_id
        self.transport=transport or self._transport

    @staticmethod
    def _transport(method,path,payload,token):
        url='https://www.googleapis.com/calendar/v3'+path
        data=None if payload is None else json.dumps(payload).encode('utf-8')
        req=urllib.request.Request(url,data=data,method=method,headers={
            'Authorization':'Bearer '+token, 'Accept':'application/json',
            'Content-Type':'application/json'})
        try:
            with urllib.request.urlopen(req,timeout=10) as resp:
                if resp.status>=300: raise InterviewError('Calendar provider rejected request')
                raw=resp.read(1024*1024+1)
                if len(raw)>1024*1024:raise InterviewError('Provider response too large')
                return json.loads(raw)
        except (urllib.error.HTTPError,urllib.error.URLError,TimeoutError,ValueError) as exc:
            # Never leak bearer tokens, URLs, or provider response bodies.
            raise InterviewError('Google Calendar request failed or timed out') from None

    def freebusy(self, start_at, end_at):
        result=self.transport('POST','/freeBusy',{
            'timeMin':start_at,'timeMax':end_at,'items':[{'id':self.calendar_id}]},self.token)
        if not isinstance(result,dict):
            raise InterviewError('Invalid Free/Busy response')
        cal=result.get('calendars',{}).get(self.calendar_id, {})
        if not isinstance(cal,dict) or 'busy' not in cal or cal.get('errors') or not isinstance(cal['busy'],list):
            raise InterviewError('Calendar availability could not be verified')
        return {'google_checked':True,'google_busy':bool(cal['busy'])}

    def insert(self, row):
        cid=urllib.parse.quote(self.calendar_id,safe='')
        payload={'summary':f"Interview — {row['company']}",
                 'description':f"{row['title']}\nRecruiter/contact: {row['contact']}\n{row['notes']}\n{row['meeting_url']}",
                 'start':{'dateTime':row['start_at'],'timeZone':row['time_zone']},
                 'end':{'dateTime':row['end_at'],'timeZone':row['time_zone']},
                 'extendedProperties':{'private':{'altron_interview_id':str(row['id'])}}}
        # No attendees field, no invitation email. Credential must be owner-authorized.
        return self.transport('POST',f'/calendars/{cid}/events?sendUpdates=none',payload,self.token)

    def get(self, event_id):
        cid=urllib.parse.quote(self.calendar_id,safe='')
        eid=urllib.parse.quote(event_id,safe='')
        return self.transport('GET',f'/calendars/{cid}/events/{eid}',None,self.token)


def _provider_matches(result,row):
    if not isinstance(result,dict) or result.get('status')!='confirmed':
        return False
    try:
        s=datetime.fromisoformat(result['start']['dateTime'].replace('Z','+00:00')).astimezone(timezone.utc)
        e=datetime.fromisoformat(result['end']['dateTime'].replace('Z','+00:00')).astimezone(timezone.utc)
    except (TypeError,ValueError,KeyError,AttributeError):
        return False
    return (s.isoformat()==row['start_at'] and e.isoformat()==row['end_at']
            and result.get('extendedProperties',{}).get('private',{}).get('altron_interview_id')==str(row['id']))


def sync_google(database, interview_id, gateway, *, owner_consent=False):
    """No blind retry after an outbound POST. Unknown result requires manual reconciliation."""
    if not owner_consent:
        raise InterviewError('Separate consent required for Google Calendar write')
    with database() as db:
        row=detail(db,interview_id)
        if row['state']!='APPROVED':
            raise InterviewError('Only locally approved requests can sync')
        check_sender(db,row['source_message_id'])
        if row['approval_digest']!=_fingerprint(row):
            raise InterviewError('Interview details changed after approval')
        if conflicts(db,row['start_at'],row['end_at'],interview_id):
            raise InterviewError('Conflicting approved interview')
        if datetime.fromisoformat(row['start_at']) <= utcnow()+timedelta(minutes=2):
            raise InterviewError('Interview start time has passed')
    # Preflight read-only availability outside a database lock.
    if gateway.freebusy(row['start_at'],row['end_at'])['google_busy']:
        raise InterviewError('Google Calendar reports a busy period; do not create an overlapping event')
    with database() as db:
        db.execute('BEGIN IMMEDIATE')
        current=detail(db,interview_id)
        check_sender(db,current['source_message_id'])
        if current['state']!='APPROVED' or _fingerprint(current)!=current['approval_digest'] or conflicts(db,current['start_at'],current['end_at'],interview_id):
            raise InterviewError('Approval or availability changed; please review again')
        db.execute("UPDATE interview_requests SET state='SYNCING',updated_at=? WHERE id=?",(stamp(),interview_id))
        event(db,interview_id,'GOOGLE_ATTEMPT_STARTED','Write reserved; no automatic retries')
    event_id=None
    try:
        receipt=gateway.insert(row)
        if not isinstance(receipt,dict) or not isinstance(receipt.get('id'),str) or not receipt['id']:
            raise InterviewError('Provider did not return a calendar event ID')
        event_id=receipt['id']
        verified=gateway.get(event_id)
        if not isinstance(verified,dict) or verified.get('id')!=event_id or not _provider_matches(verified,row):
            raise InterviewError('Calendar event read-back did not match approved details')
    except Exception:
        with database() as db:
            db.execute("UPDATE interview_requests SET state='OUTCOME_UNKNOWN',calendar_event_id=?,updated_at=? WHERE id=?",
                       (event_id,stamp(),interview_id))
            event(db,interview_id,'GOOGLE_OUTCOME_UNKNOWN','Do not retry; manually reconcile in Google Calendar')
        return {'id':interview_id,'state':'OUTCOME_UNKNOWN','provider_event_id':event_id,'verified':False}
    with database() as db:
        db.execute("UPDATE interview_requests SET state='GOOGLE_CONFIRMED',calendar_event_id=?,updated_at=? WHERE id=?",
                   (event_id,stamp(),interview_id))
        event(db,interview_id,'GOOGLE_CONFIRMED','Calendar event read back and details verified; recruiter not notified')
    return {'id':interview_id,'state':'GOOGLE_CONFIRMED','provider_event_id':event_id,'verified':True}
