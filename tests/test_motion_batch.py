"""Geometry-only projects. Run python3 -B tests/test_motion_batch.py."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image, ImageSequence

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'ntt-sticker-pack' / 'scripts'))
import deliver
import motion_batch
import quality
import review


encode = unittest.skipUnless(shutil.which('ffmpeg'), 'FFmpeg unavailable')
NOTE = 'TEST ONLY · 模拟检查记录'


def square(color, x=70):
    image = Image.new('RGBA', (240, 240))
    image.paste(color, (x, 70, x + 100, 170))
    return image


class MotionBatch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        env = patch.dict(os.environ, XDG_CACHE_HOME=str(base / 'cache'))
        env.start()
        self.addCleanup(env.stop)
        self.root = base / '模拟 测试'
        self.work = self.root / '工作' / '动效批次-v1'
        static = self.root / '工作' / '静态'
        (static / '成品').mkdir(parents=True)
        (static / '台词.txt').write_text('无字\n无字\n', encoding='utf-8')
        for i, color in enumerate(('orange', 'blue'), 1):
            square(color).save(static / '成品' / f'{i:02}.png')
        self.review('init', '模拟测试', '--count', '2')
        with patch.object(quality, 'ocr', return_value=('test', ['', ''])), redirect_stdout(StringIO()):
            deliver.build(self.root, 'static', static)
        self.review('submit', 'static', '01-静态/v1')
        self.review('approve', 'static', '1', '--reply', NOTE)
        self.batch('start', '--pilot', '1')
        for i in ('01', '02'):
            path = self.work / '方案' / i
            path.mkdir()
            shutil.copyfile(static / '成品' / f'{i}.png', path / 'body.png')
            plan = dict(layers=[dict(id='body', file='body.png', motion='jump')])
            (path / 'plan.json').write_text(json.dumps(plan), encoding='utf-8')

    def review(self, *args):
        with redirect_stdout(StringIO()):
            review.run(review.parser().parse_args([str(self.root), *args]))

    def batch(self, *args):
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            motion_batch.run(motion_batch.parser().parse_args([str(self.root), *args]))

    def render(self, i):
        self.batch('proof', '--only', i)
        self.batch('render', '--only', i)

    def seen(self, i):
        self.batch('seen', '--only', i, '--note', NOTE)

    def test_pilot_required(self):
        with self.assertRaises(ValueError):
            self.batch('proof')
        self.batch('proof', '--only', '1')
        with self.assertRaises(ValueError):
            self.batch('proof', '--only', '2')
        self.assertFalse((self.work / '预检' / '02.png').exists())

    def test_batch_writer_lock(self):
        lock = self.work/'.batch-lock'
        lock.mkdir()
        before = (self.work/motion_batch.LOG).read_bytes()
        with self.assertRaises(ValueError):
            self.batch('proof', '--only', '1')
        self.assertTrue(lock.is_dir())
        self.assertEqual(before, (self.work/motion_batch.LOG).read_bytes())
        lock.rmdir()

    @encode
    def test_recover_missing_gif_and_flag_outdated_progress(self):
        self.render('1')
        self.seen('1')
        gif = self.work/'成品'/'01.gif'
        gif.unlink()
        self.render('1')
        self.assertTrue(gif.is_file())
        self.assertNotIn('seen', motion_batch.read(self.work/motion_batch.LOG)['items']['1'])
        self.seen('1')
        square('green').save(self.work/'方案'/'01'/'body.png')
        with patch.object(motion_batch, 'summary') as report:
            self.batch('status')
        self.assertNotIn('1', report.call_args.args[0]['items'])

    @encode
    def test_rename_failure_restores_previous_files(self):
        self.render('1')
        square('red').save(self.work/'方案'/'01'/'body.png')
        self.batch('proof', '--only', '1')
        state = motion_batch.read(self.work/motion_batch.LOG)
        row = state['items']['1']
        before = {p: p.read_bytes() for name in ('资料','成品','逐帧')
                  for p in (self.work/name).rglob('*') if p.is_file()}
        original = Path.rename
        def fail_once(src, dest):
            if src.name == 'sheets' and dest == self.work/'逐帧'/'01' and src.parent.name.startswith('tmp'):
                raise OSError('test sync conflict')
            return original(src, dest)
        with patch.object(Path, 'rename', fail_once), self.assertRaises(OSError):
            motion_batch.process(self.work, 1, self.root/'01-静态/v1/成品/01.png', row, 'render')
        self.assertEqual(before, {p: p.read_bytes() for p in before})

    def test_non_key_apng(self):
        (self.work / '方案' / '01' / 'plan.json').unlink()
        seq = self.work / '连续帧' / '01'
        seq.mkdir()
        (seq / 'keys.json').write_text('[0, 5, 10, 15, 20]', encoding='utf-8')
        for i in range(36):
            square('orange', 70 + i).save(seq / f'{i:04}.png')
        self.batch('proof', '--only', '1')
        square('orange', 73).save(seq / '0003.png', save_all=True, append_images=[square('red')])
        with self.assertRaises(ValueError):
            self.batch('proof', '--only', '1')

    @encode
    def test_pilot_recheck_partial_retry_and_missing_log(self):
        self.render('1')
        with self.assertRaises(ValueError):
            self.batch('proof', '--only', '2')
        self.seen('1')
        self.batch('proof')
        self.batch('render')
        self.seen('2')
        pilot, other = (self.work / '成品' / name for name in ('01.gif', '02.gif'))
        before = pilot.read_bytes(), other.read_bytes()
        with Image.open(pilot) as gif:
            self.assertEqual(gif.info['loop'], 0)
            self.assertEqual([f.info['duration'] for f in ImageSequence.Iterator(gif)], [50] * 40)
        square('green').save(self.work / '方案' / '01' / 'body.png')
        with self.assertRaises(ValueError):
            self.seen('1')
        with self.assertRaises(ValueError):
            self.batch('render', '--only', '1')
        self.render('1')
        self.assertNotEqual(pilot.read_bytes(), before[0])
        self.assertEqual(other.read_bytes(), before[1])
        with self.assertRaises(ValueError):
            self.batch('proof', '--only', '2')
        self.seen('1')
        with redirect_stdout(StringIO()):
            deliver.build(self.root, 'gif', self.work)
        log = self.work / motion_batch.LOG
        saved = log.read_bytes()
        log.unlink()
        with self.assertRaises(ValueError):
            self.review('submit', 'gif', '02-动图/v1')
        log.write_bytes(saved)
        self.review('submit', 'gif', '02-动图/v1')

    @encode
    def test_missing_sheet(self):
        self.render('1')
        sheet = next((self.work / '逐帧' / '01').glob('*.png'))
        original = sheet.read_bytes()
        sheet.unlink()
        with self.assertRaises(ValueError):
            self.seen('1')
        sheet.write_bytes(original)
        self.seen('1')

    @encode
    def test_preserve_user_edits_on_retry(self):
        self.render('1')
        square('green').save(self.work / '方案' / '01' / 'body.png')
        self.batch('proof', '--only', '1')
        keys = self.work / '资料' / '批次关键帧' / '01'
        custom = keys / '手绘.png'
        square('red').save(custom)
        note = self.work / '逐帧' / '01' / '笔记.txt'
        note.write_text(NOTE, encoding='utf-8')
        # A conflict in the second directory must not replace the first directory.
        before = {p: p.read_bytes() for p in keys.iterdir()}
        with self.assertRaises(ValueError):
            self.batch('render', '--only', '1')
        self.assertEqual(set(keys.iterdir()), set(before))
        for path, contents in before.items():
            self.assertEqual(path.read_bytes(), contents, path.name)
        note.unlink()
        with self.assertRaises(ValueError):
            self.batch('render', '--only', '1')
        self.assertEqual(custom.read_bytes(), before[custom])
        custom.unlink()
        original = keys / '0000.png'
        square('purple').save(original)
        edited = original.read_bytes()
        with self.assertRaises(ValueError):
            self.batch('render', '--only', '1')
        self.assertEqual(original.read_bytes(), edited)


if __name__ == '__main__':
    unittest.main(verbosity=2)
