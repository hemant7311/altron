import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from altron_web.media_tools import inspect_local_video
from altron_web.research import prepare_research_item, deduplicate

class ResearchTests(unittest.TestCase):
    def test_provenance_not_fake_verification(self):
        item = prepare_research_item('Update', 'https://Example.com/article?tracking=1',
                                     '2024-01-01T12:00:00+00:00','Verified later')
        self.assertFalse(item['verified'])
        self.assertEqual(item['source_url'],'https://example.com/article')
        self.assertEqual(len(deduplicate([item,item])),1)

    def test_invalid_source(self):
        with self.assertRaises(ValueError):
            prepare_research_item('Update','http://example.com','2024-01-01T00:00:00+00:00','summary')

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'ffmpeg unavailable')
    def test_local_video_duration(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'demo.mp4'
            subprocess.run(['ffmpeg','-loglevel','error','-f','lavfi','-i','color=c=black:s=320x240:r=10',
                            '-t','1.5','-pix_fmt','yuv420p','-y',str(path)],check=True,capture_output=True)
            result=inspect_local_video(path,d)
            self.assertAlmostEqual(result['duration_seconds'],1.5,places=1)
            self.assertEqual(result['width'],320)
            self.assertEqual(result['status'],'INSPECTED_ONLY')

    def test_reject_outside_root(self):
        with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as other:
            p=Path(other)/'video.mp4';p.write_bytes(b'fake')
            with self.assertRaises(ValueError): inspect_local_video(p,root)
