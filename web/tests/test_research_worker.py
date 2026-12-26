"""V9 automated daily publisher sync smoke tests (network mocked)."""
import importlib
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from altron_web import task_queue, trending
from test_trending import RSS


class DailyResearchScheduling(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:');self.db.row_factory=sqlite3.Row
        task_queue.install(self.db)

    def tearDown(self): self.db.close()

    def test_01_daily_idempotency_and_time_zone(self):
        from altron_web.worker import schedule_daily_research
        before=datetime(2026,12,16,2,0,tzinfo=timezone.utc) # 07:30 IST
        self.assertEqual(schedule_daily_research(self.db,before),[])
        after=datetime(2026,12,16,4,0,tzinfo=timezone.utc) # 09:30 IST
        first=schedule_daily_research(self.db,after)
        second=schedule_daily_research(self.db,after)
        self.assertEqual(first,second)
        self.assertEqual(len(first),len(trending.SOURCES))
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM tasks').fetchone()[0],len(first))

    def test_02_untrusted_source_key_rejected(self):
        with self.assertRaises(ValueError):
            task_queue.enqueue(self.db,'research_feed_sync',{'source_key':'https://127.0.0.1/admin'})
        with self.assertRaises(ValueError):
            task_queue.enqueue(self.db,'research_feed_sync',{'source_key':'google_search','url':'http://localhost'})


class LocalResearchWorker(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        os.environ['ALTRON_DATA_DIR']=cls.temp.name
        sys.modules.pop('altron_web.worker',None)
        sys.modules.pop('altron_web.app',None)
        cls.mod=importlib.import_module('altron_web.worker')

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()
        os.environ.pop('ALTRON_DATA_DIR',None)

    def test_03_claim_fetch_insert_confirm_and_no_publish(self):
        from altron_web.worker import schedule_daily_research,run_one
        with self.mod.database() as db:
            schedule_daily_research(db,datetime(2026,12,16,5,tzinfo=timezone.utc))
        with patch.object(self.mod.trending,'fetch_https',return_value=RSS) as fetch:
            for _ in self.mod.trending.SOURCES:
                run_one()
        # Google Search feed imported; other provider feeds safely rejected because RSS link doesn't match their domains.
        with self.mod.database() as db:
            states=[dict(x) for x in db.execute('SELECT state,result FROM tasks ORDER BY id')]
            self.assertEqual(len(states),len(trending.SOURCES))
            self.assertTrue(all(x['state']=='COMPLETED' for x in states))
            self.assertEqual(db.execute('SELECT COUNT(*) FROM research_articles').fetchone()[0],1)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM content_plans').fetchone()[0],0)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM drafts').fetchone()[0],0)
        self.assertEqual(fetch.call_count,len(trending.SOURCES))


if __name__=='__main__': unittest.main()
