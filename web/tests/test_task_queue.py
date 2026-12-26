import sqlite3
import unittest
from datetime import datetime, timedelta, timezone

from altron_web import task_queue as q


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.db.row_factory = sqlite3.Row
        q.install(self.db)

    def tearDown(self):
        self.db.close()

    def test_process_human_review_without_publication(self):
        ident = q.enqueue(self.db, 'draft_review', {'draft_id': 4})
        self.db.commit()
        self.assertEqual(q.process_one(self.db), ident)
        record = self.db.execute('SELECT state,result FROM tasks WHERE id=?',(ident,)).fetchone()
        self.assertEqual(record['state'], 'COMPLETED')
        self.assertIn('NEEDS_HUMAN_REVIEW', record['result'])
        self.assertIn('false', record['result'])

    def test_duplicate_key_returns_same_task(self):
        first = q.enqueue(self.db, 'source_triage', {'url':'https://example.org'}, unique_key='source-example')
        second = q.enqueue(self.db, 'source_triage', {'url':'https://other.example'}, unique_key='source-example')
        self.assertEqual(first, second)
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM tasks').fetchone()[0],1)

    def test_priority_and_crash_recovery(self):
        low = q.enqueue(self.db,'draft_review', {'draft_id':1}, priority=0)
        high = q.enqueue(self.db,'draft_review', {'draft_id':2}, priority=10)
        self.db.commit()
        self.assertEqual(q.claim(self.db)['id'], high)
        self.db.commit()
        past = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
        self.db.execute('UPDATE tasks SET lease_until=? WHERE id=?',(past,high))
        self.db.commit()
        self.assertEqual(q.claim(self.db)['id'], high)
        self.db.commit()
        self.assertEqual(self.db.execute('SELECT attempt FROM tasks WHERE id=?',(high,)).fetchone()[0],2)
        self.assertNotEqual(high,low)

    def test_reject_external_platform_and_fail_after_retry_limit(self):
        with self.assertRaises(ValueError):
            q.enqueue(self.db,'publish_youtube',{'title':'unsafe'})
        ident = q.enqueue(self.db,'source_triage',{'url':'http://insecure'})
        self.db.execute('UPDATE tasks SET max_attempts=1 WHERE id=?',(ident,))
        self.db.commit()
        q.process_one(self.db)
        record=self.db.execute('SELECT state,error FROM tasks WHERE id=?',(ident,)).fetchone()
        self.assertEqual(record['state'],'FAILED')
        self.assertIn('HTTPS',record['error'])


if __name__=='__main__':
    unittest.main()
