"""V24 local test batches, including media/render tests. No external sends."""
import sys, unittest
from pathlib import Path

GROUPS={
  'graphics':{'test_graphics_studio_v16','test_motion_graphics_v17','test_visual_assets_v18','test_voice_quality_v15'},
  'media':{'test_video_editor','test_video_dubbing','test_video_publishing'},
  'security':{'test_security_reliability_v23'},
}
all_modules={p.stem for p in Path(__file__).parent.joinpath('tests').glob('test_*.py')}
GROUPS['core']=all_modules-GROUPS['graphics']-GROUPS['media']-GROUPS['security']
name=sys.argv[1] if len(sys.argv)>1 else 'core'
if name not in GROUPS:raise SystemExit('Choose core, graphics, media or security')
loader=unittest.TestLoader()
suite=unittest.TestSuite(loader.discover('tests',pattern=mod+'.py') for mod in sorted(GROUPS[name]))
r=unittest.TextTestRunner(verbosity=1).run(suite)
print(f'V24 group {name}: {r.testsRun} tests, failures={len(r.failures)}, errors={len(r.errors)}')
sys.exit(0 if r.wasSuccessful() else 1)
