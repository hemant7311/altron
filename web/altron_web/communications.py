"""ALTRON V19 — private inbound triage and explicit outbound approval.

This module does not access a WhatsApp account or mailbox. Messages are imported
via authenticated APIs until a permitted provider connector is configured.
No automatic messages, calls or interview confirmations occur.
"""
from __future__ import annotations

import hashlib
import re
import sqlite3
from datetime import datetime, timezone
from email.utils import parseaddr

CHANNELS = {'email', 'whatsapp'}
CONTACT_TYPES = {'friend', 'family', 'personal', 'company', 'recruiter', 'unknown', 'spam'}
RECRUITER_WORDS = ('interview', 'shortlisted', 'recruiter', 'recruitment', 'hiring', 'job offer',
                   'job opportunity', 'salary negotiation', 'resume', 'cv review', 'joining date')
SENSITIVE_WORDS = ('otp', 'one-time password', 'verification code', 'password', 'bank account',
                   'aadhaar', 'pan card', 'credit card', 'payment link', 'medical report',
                   'passport', 'confidential', 'security code')

class CommunicationError(ValueError):
    pass


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def install(db: sqlite3.Connection):
    db.executescript('''
      CREATE TABLE IF NOT EXISTS communication_contacts (
        channel TEXT NOT NULL, sender TEXT NOT NULL, display_name TEXT NOT NULL DEFAULT '',
        category TEXT NOT NULL CHECK(category IN ('friend','family','personal','company','recruiter','unknown','spam')),
        updated_at TEXT NOT NULL, PRIMARY KEY(channel,sender));
      CREATE TABLE IF NOT EXISTS communication_messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        channel TEXT NOT NULL CHECK(channel IN ('email','whatsapp')),
        source_id TEXT NOT NULL, sender TEXT NOT NULL, subject TEXT NOT NULL DEFAULT '',
        body TEXT NOT NULL, category TEXT NOT NULL, decision TEXT NOT NULL,
        created_at TEXT NOT NULL, UNIQUE(channel,source_id));
      CREATE TABLE IF NOT EXISTS communication_outbox (
        id INTEGER PRIMARY KEY AUTOINCREMENT, message_id INTEGER NOT NULL UNIQUE,
        body TEXT NOT NULL, content_digest TEXT NOT NULL,
        state TEXT NOT NULL CHECK(state IN ('DRAFT','APPROVED','CANCELLED','ATTEMPTED_UNVERIFIED','OUTCOME_UNKNOWN')),
        created_at TEXT NOT NULL, approved_at TEXT,
        FOREIGN KEY(message_id) REFERENCES communication_messages(id));
      CREATE TABLE IF NOT EXISTS communication_audit (
        id INTEGER PRIMARY KEY AUTOINCREMENT, message_id INTEGER NOT NULL,
        event TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL);
      CREATE INDEX IF NOT EXISTS idx_communication_created ON communication_messages(created_at DESC);
    ''')


def _clean(value: str, name: str, limit: int, required: bool = True):
    if not isinstance(value, str) or len(value) > limit or '\x00' in value:
        raise CommunicationError(f'Invalid {name}')
    value = value.strip()
    if required and not value:
        raise CommunicationError(f'{name} is required')
    return value


def normalize_sender(channel: str, sender: str):
    channel = _clean(channel, 'channel', 12).lower()
    if channel not in CHANNELS:
        raise CommunicationError('Unsupported communication channel')
    value = _clean(sender, 'sender', 254)
    if channel == 'email':
        # Do not trust a display-name or comma-separated address as a mailbox.
        if any(c in value for c in '<>\r\n,;'):
            raise CommunicationError('Use a single email address, no display name')
        _, parsed = parseaddr(value)
        if parsed != value or not re.fullmatch(r'[A-Za-z0-9.!#$%&\'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+', value):
            raise CommunicationError('Invalid email address')
        return channel, value.lower()
    if not re.fullmatch(r'\+[1-9]\d{6,14}', value):
        raise CommunicationError('WhatsApp sender must be an E.164 number, e.g. +919876543210')
    return channel, value


def save_contact(db, channel: str, sender: str, category: str, display_name: str = ''):
    channel, sender = normalize_sender(channel, sender)
    if category not in CONTACT_TYPES:
        raise CommunicationError('Unknown contact category')
    display_name = _clean(display_name, 'display name', 120, required=False)
    db.execute('''INSERT INTO communication_contacts(channel,sender,display_name,category,updated_at)
        VALUES(?,?,?,?,?) ON CONFLICT(channel,sender) DO UPDATE SET
        display_name=excluded.display_name, category=excluded.category, updated_at=excluded.updated_at''',
        (channel,sender,display_name,category,timestamp()))
    # Changing or first declaring a contact policy must invalidate old approvals:
    # otherwise a message imported as unknown could still be replied to after it
    # becomes a protected friend/family contact.
    previous = list(db.execute('''SELECT id,subject,body FROM communication_messages
                                  WHERE channel=? AND sender=?''',(channel,sender)))
    for item in previous:
        resolved_category,resolved_decision=classify(db,channel,sender,item['subject'],item['body'])
        db.execute('''UPDATE communication_messages SET category=?,decision=? WHERE id=?''',
                   (resolved_category,resolved_decision,item['id']))
        changed=db.execute('''UPDATE communication_outbox SET state='CANCELLED',approved_at=NULL
                              WHERE message_id=? AND state IN ('DRAFT','APPROVED')''',(item['id'],))
        if changed.rowcount:
            db.execute('''INSERT INTO communication_audit(message_id,event,note,created_at)
                          VALUES(?,?,?,?)''',(item['id'],'CONTACT_POLICY_CHANGED',
                          'Prior local draft or authorization invalidated.',timestamp()))
    return {'channel':channel,'sender':sender,'display_name':display_name,'category':category}


def list_contacts(db):
    return [dict(r) for r in db.execute('SELECT * FROM communication_contacts ORDER BY updated_at DESC LIMIT 250')]


def _word_match(text, terms):
    return any(re.search(r'(?<![a-z])'+re.escape(w)+r'(?![a-z])', text, flags=re.I) for w in terms)


def classify(db, channel: str, sender: str, subject: str, body: str):
    row=db.execute('SELECT category FROM communication_contacts WHERE channel=? AND sender=?', (channel,sender)).fetchone()
    declared=row['category'] if row else 'unknown'
    content=subject+'\n'+body
    if declared in ('friend','family','personal'):
        return declared,'NOTIFY_ONLY'
    if declared == 'spam':
        return 'spam','NO_REPLY'
    if _word_match(content,SENSITIVE_WORDS):
        return 'sensitive','REVIEW_REQUIRED'
    if declared == 'recruiter' or _word_match(content, RECRUITER_WORDS):
        return 'recruiter','APPROVAL_REQUIRED'
    if declared == 'company':
        return 'company','ACK_DRAFT_ONLY'
    return 'unknown','REVIEW_REQUIRED'


def import_message(db, *, channel, source_id, sender, subject='', body=''):
    channel,sender=normalize_sender(channel,sender)
    source_id=_clean(source_id,'source ID',150)
    subject=_clean(subject,'subject',250,required=False)
    body=_clean(body,'message body',12000)
    old=db.execute('SELECT id FROM communication_messages WHERE channel=? AND source_id=?',
                   (channel,source_id)).fetchone()
    if old:
        return {'id':old['id'],'duplicate':True,'sent':False}
    category,decision=classify(db,channel,sender,subject,body)
    cursor=db.execute('''INSERT INTO communication_messages
        (channel,source_id,sender,subject,body,category,decision,created_at)
        VALUES(?,?,?,?,?,?,?,?)''',(channel,source_id,sender,subject,body,category,decision,timestamp()))
    mid=cursor.lastrowid
    db.execute('INSERT INTO communication_audit(message_id,event,note,created_at) VALUES(?,?,?,?)',
               (mid,'RECEIVED','Local import only; no response sent.',timestamp()))
    return {'id':mid,'duplicate':False,'category':category,'decision':decision,'sent':False}


def list_messages(db):
    return [dict(r) for r in db.execute('''SELECT m.id,m.channel,m.source_id,m.sender,m.subject,m.body,
      m.category,m.decision,m.created_at,o.id AS draft_id,o.body AS reply_body,o.state AS draft_state
      FROM communication_messages m LEFT JOIN communication_outbox o ON o.message_id=m.id
      ORDER BY m.id DESC LIMIT 250''')]


def get_message(db, message_id):
    row=db.execute('SELECT * FROM communication_messages WHERE id=?',(message_id,)).fetchone()
    if not row:
        raise CommunicationError('Message not found')
    return dict(row)


def _digest(body):
    return hashlib.sha256(body.encode('utf-8')).hexdigest()


def draft_reply(db, message_id: int, body: str):
    message=get_message(db,message_id)
    if message['decision'] in ('NOTIFY_ONLY','NO_REPLY'):
        raise CommunicationError('Personal, saved, or spam contacts cannot receive auto-reply drafts')
    body=_clean(body,'reply',4000)
    if '\r' in body or '\x00' in body:
        raise CommunicationError('Invalid reply')
    old=db.execute('SELECT state FROM communication_outbox WHERE message_id=?',(message_id,)).fetchone()
    if old and old['state'] in ('ATTEMPTED_UNVERIFIED','OUTCOME_UNKNOWN'):
        raise CommunicationError('Message already attempted; manual reconciliation required')
    if old:
        db.execute('''UPDATE communication_outbox SET body=?,content_digest=?,state='DRAFT',approved_at=NULL
                      WHERE message_id=?''',(body,_digest(body),message_id))
    else:
        db.execute('''INSERT INTO communication_outbox
           (message_id,body,content_digest,state,created_at) VALUES(?,?,?,?,?)''',
           (message_id,body,_digest(body),'DRAFT',timestamp()))
    db.execute('INSERT INTO communication_audit(message_id,event,note,created_at) VALUES(?,?,?,?)',
               (message_id,'DRAFT_SAVED','Owner review required. No outbound action.',timestamp()))
    return {'message_id':message_id,'state':'DRAFT','sent':False}


def authorize(db, message_id: int, *, owner_approved: bool, recipient_checked: bool, text_checked: bool):
    message=get_message(db,message_id)
    if message['decision'] in ('NOTIFY_ONLY','NO_REPLY'):
        raise CommunicationError('Saved personal contacts and spam cannot be auto-replied to')
    if not (owner_approved and recipient_checked and text_checked):
        raise CommunicationError('Explicit approval, recipient review and message review required')
    row=db.execute('SELECT * FROM communication_outbox WHERE message_id=?',(message_id,)).fetchone()
    if not row or row['state']!='DRAFT':
        raise CommunicationError('A fresh draft is required before approval')
    db.execute('UPDATE communication_outbox SET state=?,approved_at=? WHERE message_id=?',
               ('APPROVED',timestamp(),message_id))
    db.execute('INSERT INTO communication_audit(message_id,event,note,created_at) VALUES(?,?,?,?)',
               (message_id,'OWNER_APPROVED','Local authorization only. External send disabled in V19.',timestamp()))
    return {'message_id':message_id,'state':'APPROVED','sent':False}


def cancel(db, message_id: int):
    row=db.execute('SELECT state FROM communication_outbox WHERE message_id=?',(message_id,)).fetchone()
    if not row or row['state'] not in ('DRAFT','APPROVED','CANCELLED'):
        raise CommunicationError('Cannot cancel a sent or uncertain message')
    db.execute("UPDATE communication_outbox SET state='CANCELLED',approved_at=NULL WHERE message_id=?",(message_id,))
    db.execute('INSERT INTO communication_audit(message_id,event,note,created_at) VALUES(?,?,?,?)',
               (message_id,'CANCELLED','Local draft/approval cancelled.',timestamp()))
    return {'message_id':message_id,'state':'CANCELLED','sent':False}


def history(db, message_id: int):
    get_message(db,message_id)
    return [dict(row) for row in db.execute('SELECT event,note,created_at FROM communication_audit WHERE message_id=? ORDER BY id',(message_id,))]


def summary(db):
    return {'inbox':db.execute('SELECT COUNT(*) FROM communication_messages').fetchone()[0],
            'review':db.execute("SELECT COUNT(*) FROM communication_messages WHERE decision IN ('REVIEW_REQUIRED','APPROVAL_REQUIRED','ACK_DRAFT_ONLY')").fetchone()[0],
            'approved_unsent':db.execute("SELECT COUNT(*) FROM communication_outbox WHERE state='APPROVED'").fetchone()[0],
            'sent_verified':0,'external_sending_enabled':False}
