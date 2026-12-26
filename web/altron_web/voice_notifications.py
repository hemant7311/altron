"""V21 private notification inbox and read-only Hindi/English/Hinglish commands.

All notifications originate from ALTRON's persisted local records. This module
never sends messages, publishes content, changes external accounts, or books calls.
Browser microphone and speech output are entirely opt-in UI capabilities.
"""
from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timezone


class VoiceCommandError(ValueError):
    pass


def stamp():
    return datetime.now(timezone.utc).isoformat()


def install(db: sqlite3.Connection):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS local_notifications (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          source_key TEXT NOT NULL UNIQUE,
          category TEXT NOT NULL,
          severity TEXT NOT NULL CHECK(severity IN ('info','important','urgent')),
          title TEXT NOT NULL,
          details TEXT NOT NULL,
          view_name TEXT NOT NULL,
          state TEXT NOT NULL DEFAULT 'UNREAD'
            CHECK(state IN ('UNREAD','READ','RESOLVED')),
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_notifications_state
            ON local_notifications(state,severity,id DESC);
    ''')


def _emit(db, key, category, severity, title, details, view, when):
    # Source key is internal only. No imported message body or credentials stored.
    db.execute('''INSERT INTO local_notifications
        (source_key,category,severity,title,details,view_name,created_at,updated_at)
        VALUES(?,?,?,?,?,?,?,?)
        ON CONFLICT(source_key) DO UPDATE SET
        category=excluded.category,severity=excluded.severity,
        title=excluded.title,details=excluded.details,view_name=excluded.view_name,
        updated_at=excluded.updated_at,
        state=CASE WHEN local_notifications.state='RESOLVED'
          THEN 'UNREAD' ELSE local_notifications.state END''',
        (key, category, severity, title, details, view, when, when))


def sync(db: sqlite3.Connection):
    """Idempotent local alert reconciliation; no network or outbound action."""
    when = stamp()
    active = set()

    for row in db.execute("SELECT id,kind FROM approvals WHERE state='PENDING'"):
        key = f"approval:{row['id']}"
        active.add(key)
        _emit(db, key, 'approval', 'important', 'Approval pending',
              f"Local {row['kind']} request #{row['id']} needs review.", 'approvals', when)

    for row in db.execute("""SELECT id,category,decision FROM communication_messages
                             WHERE decision IN ('NOTIFY_ONLY','APPROVAL_REQUIRED',
                                'REVIEW_REQUIRED','ACK_DRAFT_ONLY')"""):
        key = f"message:{row['id']}"
        active.add(key)
        if row['decision'] == 'NOTIFY_ONLY':
            label, severity = 'Saved contact message', 'info'
        elif row['category'] == 'recruiter':
            label, severity = 'Recruiter message needs review', 'important'
        elif row['category'] == 'sensitive':
            label, severity = 'Sensitive message needs review', 'urgent'
        else:
            label, severity = 'Incoming message needs review', 'info'
        _emit(db, key, 'message', severity, label,
              f"Message #{row['id']} is stored locally; no reply sent.",
              'communications', when)

    for row in db.execute("""SELECT r.id,r.interview_id,r.offset_minutes
                             FROM interview_reminders r
                             JOIN interview_requests i ON i.id=r.interview_id
                             WHERE r.state='DUE'
                               AND i.state IN ('APPROVED','GOOGLE_CONFIRMED')"""):
        key = f"interview-reminder:{row['id']}"
        active.add(key)
        _emit(db, key, 'interview', 'urgent', 'Interview reminder due',
              f"Interview #{row['interview_id']} reminder ({row['offset_minutes']} minutes).",
              'interviews', when)

    for row in db.execute("SELECT id FROM tasks WHERE state='FAILED'"):
        key = f"task-failed:{row['id']}"
        active.add(key)
        _emit(db, key, 'task', 'important', 'Local task failed',
              f"Task #{row['id']} failed. Review task details.", 'tasks', when)

    # Resolve previously seen alerts only when their source no longer needs attention.
    for row in db.execute("SELECT id,source_key FROM local_notifications WHERE state!='RESOLVED'"):
        if row['source_key'] not in active:
            db.execute("UPDATE local_notifications SET state='RESOLVED',updated_at=? WHERE id=?",
                       (when, row['id']))
    return summary(db)


def summary(db: sqlite3.Connection):
    rows = db.execute("""SELECT severity,COUNT(*) AS n FROM local_notifications
                         WHERE state='UNREAD' GROUP BY severity""").fetchall()
    by_severity = {item['severity']: item['n'] for item in rows}
    return {'unread': sum(by_severity.values()), 'urgent': by_severity.get('urgent', 0),
            'important': by_severity.get('important', 0),
            'source': 'LOCAL_RECORDS_ONLY', 'external_notifications_sent': False}


def list_notifications(db: sqlite3.Connection, *, include_resolved=False):
    where = '' if include_resolved else "WHERE state!='RESOLVED'"
    return [dict(item) for item in db.execute(f'''SELECT id,category,severity,title,details,
             view_name,state,created_at,updated_at FROM local_notifications
             {where} ORDER BY
             CASE severity WHEN 'urgent' THEN 0 WHEN 'important' THEN 1 ELSE 2 END,
             id DESC LIMIT 200''')]


def acknowledge(db: sqlite3.Connection, notification_id: int):
    if not isinstance(notification_id, int) or notification_id < 1:
        raise VoiceCommandError('Invalid notification')
    row = db.execute('SELECT state FROM local_notifications WHERE id=?',
                     (notification_id,)).fetchone()
    if not row:
        raise VoiceCommandError('Notification not found')
    if row['state'] == 'RESOLVED':
        raise VoiceCommandError('Notification is no longer active')
    db.execute("UPDATE local_notifications SET state='READ',updated_at=? WHERE id=?",
               (stamp(), notification_id))
    return {'id': notification_id, 'state': 'READ'}


def _count(db, query):
    return db.execute(query).fetchone()[0]


def local_status(db):
    return {
        'pending_approvals': _count(db, "SELECT COUNT(*) FROM approvals WHERE state='PENDING'"),
        'messages_to_review': _count(db, """SELECT COUNT(*) FROM communication_messages
              WHERE decision IN ('REVIEW_REQUIRED','APPROVAL_REQUIRED','ACK_DRAFT_ONLY')"""),
        'saved_contact_messages': _count(db, "SELECT COUNT(*) FROM communication_messages WHERE decision='NOTIFY_ONLY'"),
        'interviews_approved_local': _count(db, "SELECT COUNT(*) FROM interview_requests WHERE state='APPROVED'"),
        'interviews_google_confirmed': _count(db, "SELECT COUNT(*) FROM interview_requests WHERE state='GOOGLE_CONFIRMED'"),
        'interviews_needing_approval': _count(db, "SELECT COUNT(*) FROM interview_requests WHERE state='DRAFT'"),
        'due_interview_reminders': _count(db, "SELECT COUNT(*) FROM interview_reminders WHERE state='DUE'"),
        'pending_tasks': _count(db, "SELECT COUNT(*) FROM tasks WHERE state='PENDING'"),
        'failed_tasks': _count(db, "SELECT COUNT(*) FROM tasks WHERE state='FAILED'"),
        'local_job_drafts': _count(db, 'SELECT COUNT(*) FROM application_drafts'),
        'provider_confirmed_applications': _count(db, """SELECT COUNT(*) FROM application_external_submissions
            WHERE state='SUBMITTED_VERIFIED' AND confirmation_id!=''"""),
        'research_articles_imported': _count(db, 'SELECT COUNT(*) FROM research_articles'),
    }


def _has(query, phrases):
    return any(phrase in query for phrase in phrases)


def interpret(db: sqlite3.Connection, command: str, language: str = 'auto'):
    """Read-only interpreter: NEVER dispatch a task, reply, upload or calendar write."""
    if language not in ('auto','hi-IN','en-IN'):
        raise VoiceCommandError('Unsupported language')
    if not isinstance(command, str) or not (1 <= len(command.strip()) <= 240):
        raise VoiceCommandError('Command must contain 1–240 characters')
    if any(ord(c) < 32 and c not in '\n\t' for c in command):
        raise VoiceCommandError('Control characters are not allowed')
    q = ' '.join(command.casefold().split())
    unsafe = ('delete', 'remove', 'send', 'reply', 'submit', 'apply now', 'publish',
              'password', 'token', 'secret', 'otp', 'schedule now', 'cancel',
              'हटाओ', 'भेजो', 'डिलीट', 'पब्लिश', 'पासवर्ड', 'ओटीपी', 'लगाओ', 'कैंसल', 'रद्द करो')
    if _has(q, unsafe):
        return {'intent':'restricted', 'view_name':None,
                'response':'This voice assistant only reads local status. Use the authenticated dashboard and its explicit approval checks for actions.',
                'executed':False,'external_action_performed':False}
    stats = local_status(db)
    if _has(q, ('interview','meeting','इंटरव्यू','मीटिंग')):
        response = (f"{stats['interviews_needing_approval']} interview proposals need approval; "
                    f"{stats['interviews_approved_local']} approved locally; "
                    f"{stats['interviews_google_confirmed']} confirmed in Google Calendar records. "
                    f"{stats['due_interview_reminders']} local reminders due.")
        intent, view = 'interviews','interviews'
    elif _has(q, ('approval','permission','approve','अनुमति','अप्रूवल')):
        response = f"{stats['pending_approvals']} generic requests pending. {stats['messages_to_review']} messages need review."
        intent, view = 'approvals','approvals'
    elif _has(q, ('message','whatsapp','email','mail','मैसेज','व्हाट्सएप','ईमेल','संदेश')):
        response = (f"{stats['messages_to_review']} incoming messages need review; "
                    f"{stats['saved_contact_messages']} saved-contact messages are notify-only. No message was sent.")
        intent, view = 'communications','communications'
    elif _has(q, ('job','naukri','apply','application','नौकरी','जॉब','आवेदन')):
        response = (f"{stats['local_job_drafts']} local application drafts; "
                    f"{stats['provider_confirmed_applications']} provider-confirmed application receipts in the ALTRON database. "
                    'Manual reports are not verified submissions.')
        intent, view = 'jobs','jobs'
    elif _has(q, ('task','work','kaam','काम','टास्क','worker')):
        response = (f"{stats['pending_tasks']} local tasks pending; "
                    f"{stats['failed_tasks']} failed tasks. These are local task records, not proof of external execution.")
        intent, view = 'tasks','tasks'
    elif _has(q, ('research','news','trending','न्यूज़','समाचार','रिसर्च','खबर')):
        response = (f"{stats['research_articles_imported']} publisher-feed articles imported locally. "
                    'Article claims have not been independently fact-checked.')
        intent, view = 'research','research'
    elif _has(q, ('help','commands','मदद','कमांड')):
        response = ('Ask for status, jobs, interviews, messages, approvals, research, or tasks. '
                    'In Hindi you can ask: आज के इंटरव्यू बताओ, नौकरी स्टेटस बताओ, मेरे मैसेज बताओ.')
        intent, view = 'help',None
    elif _has(q, ('status','report','brief','summary','altron','स्टेटस','रिपोर्ट','बताओ','बता')):
        response = (f"ALTRON local status: {stats['pending_approvals']} approvals pending, "
                    f"{stats['messages_to_review']} messages to review, "
                    f"{stats['interviews_needing_approval']} interview proposals and "
                    f"{stats['pending_tasks']} queued local tasks. No external activity inferred.")
        intent, view = 'overview','overview'
    else:
        response = ('Command not recognized. Say status, jobs, interviews, messages, approvals, research or tasks. '
                    'I will not execute an unrecognized instruction.')
        intent, view = 'unknown',None
    if language == 'hi-IN' or (language == 'auto' and re.search(r'[\u0900-\u097f]', q)):
        if intent == 'interviews':
            response = (f"{stats['interviews_needing_approval']} इंटरव्यू प्रस्ताव अनुमोदन के लिए बाकी हैं। "
                        f"{stats['interviews_approved_local']} स्थानीय रूप से स्वीकृत और "
                        f"{stats['interviews_google_confirmed']} Google Calendar में पुष्टि वाले हैं। "
                        f"{stats['due_interview_reminders']} स्थानीय रिमाइंडर बाकी हैं।")
        elif intent == 'communications':
            response = (f"{stats['messages_to_review']} संदेशों की जाँच बाकी है। "
                        f"{stats['saved_contact_messages']} सेव किए गए कॉन्टैक्ट के संदेश केवल सूचना के लिए हैं। कोई संदेश भेजा नहीं गया।")
        elif intent == 'approvals':
            response = f"{stats['pending_approvals']} सामान्य अनुमोदन और {stats['messages_to_review']} संदेशों की जाँच बाकी है।"
        elif intent == 'jobs':
            response = (f"{stats['local_job_drafts']} स्थानीय जॉब एप्लिकेशन ड्राफ्ट हैं। "
                        f"ALTRON डेटाबेस में {stats['provider_confirmed_applications']} provider-confirmed आवेदन दर्ज हैं। "
                        'मैनुअल रिपोर्ट को सत्यापित आवेदन नहीं माना गया है।')
        elif intent == 'tasks':
            response = f"{stats['pending_tasks']} स्थानीय टास्क बाकी हैं और {stats['failed_tasks']} असफल हैं। यह बाहरी कार्य पूरा होने का प्रमाण नहीं है।"
        elif intent == 'research':
            response = f"{stats['research_articles_imported']} रिसर्च लेख स्थानीय रूप से आयात हुए हैं। खबरों के दावे अलग से सत्यापित नहीं हैं।"
        elif intent == 'overview':
            response = (f"ALTRON लोकल स्थिति: {stats['pending_approvals']} अनुमोदन बाकी, "
                        f"{stats['messages_to_review']} संदेश जाँच के लिए, "
                        f"{stats['interviews_needing_approval']} इंटरव्यू प्रस्ताव और "
                        f"{stats['pending_tasks']} टास्क कतार में हैं।")
        elif intent == 'help':
            response = 'आप स्टेटस, नौकरी, इंटरव्यू, मैसेज, अनुमति, रिसर्च या टास्क पूछ सकते हैं। यह सहायक केवल जानकारी देता है।'
        else:
            response = 'कमांड समझ नहीं आई। केवल स्टेटस या किसी मॉड्यूल की जानकारी पूछें। कोई कार्रवाई नहीं की गई है।'
    return {'intent':intent,'view_name':view,'response':response,
            'executed':False,'external_action_performed':False,
            'basis':'LOCAL_DATABASE_ONLY'}
