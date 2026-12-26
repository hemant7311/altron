"""Run V23 regression in bounded groups; no external API actions."""
import sys, unittest
from pathlib import Path

group = sys.argv[1] if len(sys.argv)>1 else 'a'
b = {'test_graphics_studio_v16','test_motion_graphics_v17','test_visual_assets_v18','test_voice_quality_v15'}
c = {'test_video_editor','test_video_dubbing','test_video_publishing'}
all_tests=set(p.stem for p in Path('tests').glob('test_*.py'))
if group=='a': mods=all_tests-b-c-{'test_security_reliability_v23'}
elif group=='b':mods=b
elif group=='c':mods=c
elif group=='v23':mods={'test_security_reliability_v23'}
else:raise SystemExit('a, b, c, v23 only')
loader=unittest.TestLoader()
suite=unittest.TestSuite(loader.loadTestsFromName('test_'+mod) if False else loader.discover('tests',pattern=mod+'.py') for mod in sorted(mods))
runner=unittest.TextTestRunner(verbosity=1)
result=runner.run(suite)
print(f'V23 regression group {group}: {result.testsRun} tests, failures={len(result.failures)}, errors={len(result.errors)}')
sys.exit(not result.wasSuccessful())
