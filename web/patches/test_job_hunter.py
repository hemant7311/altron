import unittest
from job_hunter import JobHunter
class Provider:
    def search(self, profile):
        job = dict(id='1',title='SEO Executive',company='Test fixture',url='https://example.com/job/1',required_skills=['SEO','Python'])
        return [job,job,dict(job,id='2',url='http://example.com')]
class DiscoveryTests(unittest.TestCase):
    def test_no_provider(self):
        self.assertEqual(JobHunter().scan_job_openings(), [])
    def test_discovery_dedup_match(self):
        jobs=JobHunter({'skills':['seo']},{'Indeed':Provider()}).scan_job_openings()
        self.assertEqual(len(jobs),1)
        self.assertEqual(jobs[0]['match_score'],50)
        self.assertEqual(jobs[0]['status'],'DISCOVERED')
    def test_unknown_requirements(self):
        self.assertIsNone(JobHunter().match_score({}))
    def test_no_fake_apply(self):
        self.assertEqual(JobHunter().auto_apply({'id':'1'})['status'],'NOT_SUBMITTED')
    def test_no_fabricated_cover_letter(self):
        self.assertNotIn('expert',JobHunter().generate_cover_letter('SEO','Company'))
