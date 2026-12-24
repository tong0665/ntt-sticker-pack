"""End-to-end delivery checks using only bundled samples and an isolated project."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from PIL import Image

SKILL = Path(__file__).resolve().parents[1] / 'ntt-sticker-pack'
sys.path.insert(0, str(SKILL / 'scripts'))
import album
import deliver
import quality
import review


class AutoDelivery(unittest.TestCase):
    def command(self, *args):
        review.run(review.parser().parse_args([str(self.root), *args]))

    def log(self):
        return json.loads((self.root / review.STATE).read_text(encoding='utf-8'))

    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        output = redirect_stdout(StringIO())
        output.__enter__()
        self.addCleanup(output.__exit__, None, None, None)
        self.root = Path(workspace.name).resolve() / 'sample'
        self.command('init', '测试', '--count', '1')
        for idx, (stage, sample) in enumerate([('static','examples/sign.png'), ('gif','motion/sign.gif')]):
            work = self.root / '工作' / stage
            (work / '成品').mkdir(parents=True)
            src = SKILL / 'assets' / sample
            shutil.copyfile(src, work / '成品' / ('01-测试' + src.suffix))
            if stage == 'static':
                (work / '台词.txt').write_text('测试', encoding='utf-8')
            with patch.object(quality, 'ocr', return_value=('mock', ['测试'])):
                deliver.build(self.root, stage, work)
            self.command('submit', stage, deliver.DIRS[idx] + '/v1')
            self.assertEqual(self.log()['steps'][idx]['state'], 'pending')
            with self.assertRaises(ValueError):
                self.command('export')
            with self.assertRaises(ValueError):
                deliver.build(self.root, 'promo', work)
            self.command('approve', stage, '1', '--reply', 'TEST ONLY')

        self.work = self.root / '工作' / 'promo'
        self.out = self.root / '定稿表情'
        self.v1 = self.root / '03-配图/v1'
        self.text = self.root / album.OUTPUT
        (self.work / '成品').mkdir(parents=True)
        for i, size in enumerate(quality.PROMO, 1):
            sample = Image.new('RGBA', size, 'orange')
            if size == (50, 50):
                sample = Image.new('RGBA', size)
                sample.paste('blue', (4, 4, 46, 46))
            sample.save(self.work / '成品' / f'{i:02}.png')
        self.doc = {album.NAMES: list('一二三四五'), album.TIPS: list('甲乙丙丁戊'),
                    album.INTRO: '测试', album.KEYS: {'01-测试.gif': '测试'}}
        self.write_copy(self.work)

    def write_copy(self, work):
        (work / album.INPUT).write_text(json.dumps(self.doc), encoding='utf-8')

    def test_delivery_and_copy_revision(self):
        deliver.build(self.root, 'promo', self.work)
        log = self.log()
        self.assertEqual([e['stage'] for e in log['history'] if e['action']=='approve'], ['static','gif'])
        self.assertEqual(log['steps'][2]['state'], 'finalized')
        self.assertEqual(log['history'][-1]['action'], 'finalize')
        self.assertNotIn('reply', log['history'][-1])
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), ['GIF', '配图'])
        self.assertEqual(self.text.read_bytes(), (self.v1 / album.OUTPUT).read_bytes())
        for name, folder, count in [('GIF', '02-动图/v1/成品', 1), ('配图', '03-配图/v1/成品', 5)]:
            files = list((self.out / name).iterdir())
            self.assertEqual(len(files), count)
            for p in files:
                self.assertEqual(p.read_bytes(), (self.root / folder / p.name).read_bytes())
        with zipfile.ZipFile(self.v1 / '上传.zip') as z:
            self.assertEqual(len(z.namelist()), 5)
        self.command('export')
        self.assertEqual(self.log(), log)
        self.command('revise', 'promo', '--copy-only', '--note', '修改简介')
        self.doc[album.INTRO] = '修改后的简介'
        work = self.root / '工作' / 'v2'
        work.mkdir()
        self.write_copy(work)
        original = self.text.read_bytes()
        with patch.object(deliver, 'save', side_effect=OSError('write failed')):
            with self.assertRaises(OSError):
                deliver.build(self.root, 'promo', work)
        self.assertEqual(self.text.read_bytes(), original)
        self.assertFalse((self.v1.parent / 'v2').exists())
        deliver.build(self.root, 'promo', work)
        self.assertIn(self.doc[album.INTRO], self.text.read_text(encoding='utf-8'))
        self.assertEqual(self.log()['steps'][2]['version'], 2)
        for p in (self.out / '配图').iterdir():
            self.assertEqual(p.read_bytes(), (self.v1 / '成品' / p.name).read_bytes())

    def test_failure_and_retry(self):
        before = self.log()
        (self.work / album.INPUT).unlink()
        with self.assertRaises(ValueError):
            deliver.build(self.root, 'promo', self.work)
        self.write_copy(self.work)
        with patch.object(quality, 'validate_submit', side_effect=ValueError('bad package')):
            with self.assertRaisesRegex(ValueError, 'bad package'):
                deliver.build(self.root, 'promo', self.work)
        self.assertFalse(self.v1.exists() or self.text.exists() or self.out.exists())
        self.text.write_text('custom', encoding='utf-8')
        with self.assertRaises(ValueError):
            deliver.build(self.root, 'promo', self.work)
        self.assertEqual(self.text.read_bytes(), b'custom')
        self.assertEqual(self.log(), before)
        self.assertFalse(self.v1.exists() or self.out.exists())
        self.text.unlink()
        deliver.build(self.root, 'promo', self.work)
        self.assertTrue(self.out.is_dir())

    def test_legacy_pending(self):
        # Reproduce the last step of the v2.2.0 workflow with a sealed, pending package.
        deliver.build(self.root, 'promo', self.work)
        log = self.log()
        log.pop('delivery')
        log['steps'][2]['state'] = 'pending'
        log['history'][-1]['action'] = 'submit'
        review.save(self.root / review.STATE, log)
        self.text.unlink()
        shutil.rmtree(self.out)
        txt = self.v1 / album.OUTPUT
        original = txt.read_bytes()
        txt.write_bytes(b'stale')
        with self.assertRaises(ValueError):
            self.command('export')
        self.assertEqual(self.log(), log)
        self.assertFalse(self.text.exists() or self.out.exists())
        txt.write_bytes(original)
        self.command('export')
        self.assertEqual(self.log()['history'][:-1], log['history'])
        self.assertEqual(self.log()['history'][-1]['action'], 'finalize')
        self.assertEqual(self.text.read_bytes(), original)
        self.assertEqual(len(list(self.out.rglob('*.*'))), 6)


if __name__ == '__main__':
    unittest.main(verbosity=2)
