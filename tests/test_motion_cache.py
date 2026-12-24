"""Run python3 -B tests/test_motion_cache.py. Uses isolated projects and user keys."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from io import StringIO
import json
import os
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
import check_media
import deliver
import motion_review
import quality
import review


def sample(path, shift=0, loop=0):
    frames = []
    for i in range(4):
        frame = Image.new('RGBA', (240, 240))
        x = 30 + 10 * i + shift
        frame.paste('orange', (x, 30, x + 80, 110))
        frames.append(frame)
    frames[0].save(path, save_all=True, append_images=frames[1:],
                   loop=loop, duration=[40, 70, 90, 50], disposal=2)


class MotionCache(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        env = patch.dict(os.environ, XDG_CACHE_HOME=str(base / 'user-cache'))
        env.start()
        self.addCleanup(env.stop)
        self.root = base / 'project'
        self.folder = self.root / '工作' / 'gif' / '成品'
        self.folder.mkdir(parents=True)
        self.cache = self.root / '工作' / '.ntt-cache'
        self.gif = self.folder / '01-动作.gif'
        sample(self.gif)

    def check(self):
        return check_media.inspect_cached(self.gif, 'gif', self.root)

    def test_identity_filename_and_checks(self):
        expected = check_media.inspect(self.gif, 'gif')
        self.assertFalse(self.cache.exists())
        self.assertEqual(self.check(), expected)
        second = self.folder / '02-复用.gif'
        shutil.copyfile(self.gif, second)
        with patch.object(check_media, 'inspect', side_effect=AssertionError('unexpected decode')):
            self.assertEqual(check_media.inspect_cached(second, 'gif', self.root)[0], 2)
            with self.assertRaisesRegex(ValueError, '画面相同'):
                quality.manifest(self.folder, 'gif', 2, root=self.root)
            for name in ('bad.gif', '03.png'):
                bad = self.folder / name
                shutil.copyfile(second, bad)
                with self.assertRaises(ValueError):
                    check_media.inspect_cached(bad, 'gif', self.root)
        before = self.gif.stat()
        sample(self.gif, loop=1)
        os.utime(self.gif, ns=(before.st_atime_ns, before.st_mtime_ns))
        with self.assertRaisesRegex(ValueError, '无限循环'):
            self.check()

    def test_corruption_wrong_content_and_different_runtime(self):
        expected = self.check()
        entry, = self.cache.rglob('*.cache')
        old = entry.read_bytes()
        for bad in (b'corrupt', old[:-1] + b'X'):
            entry.write_bytes(bad)
            with patch.object(check_media, 'inspect', wraps=check_media.inspect) as inspect:
                self.assertEqual(self.check(), expected)
                self.assertEqual(inspect.call_count, 1)
        sample(self.gif, shift=25)
        new = self.check()
        self.assertNotEqual(new[-1], expected[-1])
        for path in self.cache.rglob('*.cache'):
            path.write_bytes(old)
        self.assertEqual(self.check(), new)
        with patch.object(check_media.PIL, '__version__', 'other'), \
                patch.object(check_media, 'inspect', wraps=check_media.inspect) as inspect:
            self.assertEqual(self.check(), new)
            self.assertEqual(inspect.call_count, 1)
        with patch.dict(os.environ, XDG_CACHE_HOME=str(self.root.parent / 'other-computer')), \
                patch.object(check_media, 'inspect', wraps=check_media.inspect) as inspect:
            self.assertEqual(self.check(), new)
            self.assertEqual(inspect.call_count, 1)

    def test_parallel_and_unwritable(self):
        expected = check_media.inspect(self.gif, 'gif')
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(list(pool.map(lambda _: self.check(), range(8))), [expected] * 8)
        with patch.object(check_media, 'inspect', side_effect=AssertionError('unexpected decode')):
            self.assertEqual(self.check(), expected)
        self.assertEqual(len(list(self.cache.rglob('*.cache'))), 1)
        shutil.rmtree(self.cache)
        self.cache.write_text('occupied')
        self.assertEqual(self.check(), expected)
        self.assertEqual(self.cache.read_text(), 'occupied')

    def test_symlink_cache_and_gif_changed_during_check(self):
        external = self.root.parent / 'outside'
        external.mkdir()
        try:
            self.cache.symlink_to(external, target_is_directory=True)
        except OSError:
            self.skipTest('symlinks unavailable')
        motion = {}
        check_media.inspect_cached(self.gif, 'gif', self.root, motion=motion)
        self.assertEqual(list(external.iterdir()), [])
        self.cache.unlink()
        expected = self.check()
        entry, = self.cache.rglob('*.cache')
        target = external / 'keep'
        entry.rename(target)
        before = target.read_bytes()
        entry.symlink_to(target)
        with patch.object(check_media, 'inspect', wraps=check_media.inspect) as inspect:
            self.assertEqual(self.check(), expected)
            self.assertEqual(inspect.call_count, 1)
        self.assertTrue(entry.is_symlink())
        self.assertEqual(target.read_bytes(), before)
        sample(self.gif, shift=20)
        with self.assertRaisesRegex(ValueError, '发生了变化'):
            motion_review.make_page({'steps': [{}, {}]}, {1: self.gif}, {1: self.gif}, motion=motion)

    def command(self, *args):
        review.run(review.parser().parse_args([str(self.root), *args]))

    def test_package_submit_repair_and_page_integrity(self):
        static = self.root / '工作' / 'static'
        (static / '成品').mkdir(parents=True)
        (static / '台词.txt').write_text('甲\n乙', encoding='utf-8')
        stills = {}
        for k, name in enumerate(['sign', 'pop'], 1):
            src = SKILL / 'assets' / ('examples/sign.png' if k == 1 else 'motion/pop.png')
            stills[k] = static / '成品' / f'{k:02}-{name}.png'
            shutil.copyfile(src, stills[k])
        other = self.folder / '02-另一枚.gif'
        sample(other, shift=10)
        with redirect_stdout(StringIO()), patch.object(quality, 'ocr', return_value=('test', ['甲', '乙'])):
            self.command('init', '离线测试', '--count', '2')
            deliver.build(self.root, 'static', static)
            self.command('submit', 'static', '01-静态/v1')
            self.command('approve', 'static', '1', '--reply', 'TEST ONLY')
            data = json.loads((self.root / review.STATE).read_text(encoding='utf-8'))
            expected = motion_review.make_page(data, {1: self.gif, 2: other}, stills)
            first = self.root / '02-动图' / 'v1'
            page = first / motion_review.PAGE
            with patch.object(check_media, 'frame_url', wraps=check_media.frame_url) as render:
                self.check()
                self.assertEqual(render.call_count, 4)
                deliver.build(self.root, 'gif', self.folder.parent)
                self.assertEqual(render.call_count, 8)
                self.assertEqual(page.read_text(encoding='utf-8'), expected)
                page.write_text(expected + '!', encoding='utf-8')
                with self.assertRaisesRegex(ValueError, '逐帧'):
                    self.command('submit', 'gif', '02-动图/v1')
                page.write_text(expected, encoding='utf-8')
                self.command('submit', 'gif', '02-动图/v1')
                self.assertEqual(render.call_count, 8)
                self.command('revise', 'gif', '--only', '2', '--note', 'test')
                work = self.root / '工作' / 'repair'
                (work / '成品').mkdir(parents=True)
                sample(work / '成品' / other.name, shift=25)
                deliver.build(self.root, 'gif', work)
                self.command('submit', 'gif', '02-动图/v2')
                self.assertEqual(render.call_count, 12)
            second = first.parent / 'v2'
            self.assertEqual((second / '成品' / self.gif.name).read_bytes(), self.gif.read_bytes())
            self.assertFalse(list(first.parent.rglob('*.cache')))
            with zipfile.ZipFile(second / '上传.zip') as archive:
                self.assertEqual(set(archive.namelist()), {self.gif.name, other.name})
            shutil.rmtree(self.cache)
            self.command('status')


if __name__ == '__main__':
    unittest.main(verbosity=2)
