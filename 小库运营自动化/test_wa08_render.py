import unittest,tempfile,subprocess
from pathlib import Path
from unittest.mock import patch,Mock
from PIL import Image
from wa08_render import render_png,render_args
class LocalRenderTests(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory(prefix='wa08-render-unit-');self.root=Path(self.t.name);self.html=self.root/'input.html';self.html.write_text('<html><body>本地截图校验</body></html>');self.out=self.root/'out.png'
 def tearDown(self):self.t.cleanup()
 def test_exit_zero_without_new_image_does_not_reuse_old(self):
  Image.new('RGB',(1280,1600),'red').save(self.out);before=self.out.read_bytes();proc=Mock();proc.wait.return_value=0
  with patch('wa08_render.subprocess.Popen',return_value=proc):
   with self.assertRaisesRegex(RuntimeError,'no NEW PNG'):render_png(self.html,self.out)
  self.assertEqual(self.out.read_bytes(),before)
 def test_uniform_blank_image_rejected(self):
  def popen(cmd,**kw):
   p=next(v.split('=',1)[1] for v in cmd if v.startswith('--screenshot='));Image.new('RGB',(1280,1600),'white').save(p);proc=Mock();proc.wait.return_value=0;return proc
  with patch('wa08_render.subprocess.Popen',side_effect=popen):
   with self.assertRaisesRegex(RuntimeError,'Invalid/blank'):render_png(self.html,self.out)
  self.assertFalse(self.out.exists())
 def test_nonzero_renderer_is_fatal(self):
  proc=Mock();proc.wait.return_value=7
  with patch('wa08_render.subprocess.Popen',return_value=proc):
   with self.assertRaisesRegex(RuntimeError,'exit=7'):render_png(self.html,self.out)
 def test_external_asset_is_refused_before_launch(self):
  self.html.write_text('<img src="https://example.invalid/network.png">')
  with patch('wa08_render.subprocess.Popen') as popen:
   with self.assertRaises(ValueError):render_png(self.html,self.out)
   popen.assert_not_called()
 def test_pdf_and_remote_navigation_refused(self):
  with self.assertRaises(ValueError):render_args(['--print-to-pdf=output.pdf','https://example.invalid'])
 def test_timeout_kills_only_the_owned_process_group(self):
  proc=Mock(pid=123456,returncode=-9);proc.wait.side_effect=[subprocess.TimeoutExpired('chrome',90),-9]
  with patch('wa08_render.subprocess.Popen',return_value=proc),patch('wa08_render.os.killpg') as kill:
   with self.assertRaisesRegex(RuntimeError,'timeout'):render_png(self.html,self.out)
   kill.assert_called_once();self.assertEqual(kill.call_args.args[0],123456)
 def test_legacy_confirmation_is_private_not_stale_public_claim(self):
  from singlepack import finalize_stage
  stage=self.root/'stage';inside=stage/'internal';outside=stage/'franchisee';inside.mkdir(parents=True);outside.mkdir();(self.root/'review').mkdir()
  old='旧微信确认页：匹配声明0/0，只建议，未改线上。'
  (inside/'请微信回复确认.html').write_text(old);(outside/'请微信回复确认.html').write_text(old)
  single=finalize_stage(self.root,{'store_short':'回归样例','date8':'20261107'})
  self.assertFalse((single/'请微信回复确认.html').exists())
  self.assertEqual((self.root/'_internal_evidence/legacy_confirmation/请微信回复确认.html').read_text(),old)
if __name__=='__main__':unittest.main(verbosity=2)
