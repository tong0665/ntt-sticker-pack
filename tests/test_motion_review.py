"""Run from a checkout with python3 -B tests/test_motion_review.py (Pillow 10+)."""
import base64
import contextlib
from io import BytesIO, StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image

SKILL = Path(__file__).resolve().parents[1] / 'ntt-sticker-pack'
sys.path.insert(0, str(SKILL / 'scripts'))
import check_media
import motion_review


class MotionReview(unittest.TestCase):
    def test_single_frame_pop_including_wraparound(self):
        def flags(sequence):
            thumbs = [Image.new('RGBa', (48, 48), (v, v, v, 255)) for v in sequence]
            return check_media.motion_flags(thumbs)[1:]

        self.assertEqual(flags([0, 3, 6, 9, 12, 9, 6, 3]), ([], []))
        self.assertEqual(flags([15] * 8), ([], []))
        for i in (0, 3, 7):
            levels = [15] * 8
            levels[i] = 180
            marked, notes = flags(levels)
            self.assertIn(i, marked)
            self.assertTrue(any('闪回' in n and f'{i:02}' in n for n in notes))
            if i in (0, 7):
                self.assertTrue({0, 7} <= set(marked))
                self.assertTrue(any('首尾' in n for n in notes))

    def test_original_timing_and_numbered_stills(self):
        with tempfile.TemporaryDirectory() as tmp:
            gif = Path(tmp) / '11-test.gif'
            frames = [Image.new('RGB', (240, 240), color) for color in ('red', 'green', 'blue')]
            ms = [40, 90, 50]
            frames[0].save(gif, save_all=True, append_images=frames[1:], duration=ms, loop=0)
            data = dict(title='测试</script>', steps=[{}, dict(version=3, only=[11])])
            files = {11: gif, 4: SKILL / 'assets/motion/sign.gif'}
            stills = {4: SKILL / 'assets/examples/sign.png', 11: SKILL / 'assets/motion/start.png'}
            with self.assertRaisesRegex(ValueError, '编号'):
                motion_review.make_page(data, files, {11: stills[11]})
            page = motion_review.make_page(data, files, stills)
            self.assertEqual(page.count('</script>'), 1)
            body, _ = json.JSONDecoder().raw_decode(page.split('const data=', 1)[1])
            self.assertEqual(body['title'], data['title'])
            self.assertEqual(body['only'], [11])
            self.assertEqual([row['id'] for row in body['items']], [4, 11])
            for row in body['items']:
                self.assertEqual(base64.b64decode(row['still'].split(',')[1]), stills[row['id']].read_bytes())
            item = body['items'][1]
            self.assertEqual(item['ms'], ms)
            self.assertEqual(len(item['frames']), len(frames))
            for uri, frame in zip(item['frames'], frames):
                with Image.open(BytesIO(base64.b64decode(uri.split(',')[1]))) as decoded:
                    self.assertEqual(decoded.convert('RGB').tobytes(), frame.tobytes())
            with self.assertRaisesRegex(ValueError, '帧号 00'):
                check_media.inspect(gif, 'gif')

    def test_numbered_sheets_do_not_overwrite(self):
        files = {4: SKILL / 'assets/motion/sign.gif'}
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(StringIO()):
            dst = Path(tmp) / 'review'
            motion_review.sheets(files, dst)
            self.assertEqual(sorted(p.name for p in dst.iterdir()),
                             ['04-0000-0019.png', '04-0020-0039.png'])
            with self.assertRaises(FileExistsError):
                motion_review.sheets(files, dst)


if __name__ == '__main__':
    unittest.main(verbosity=2)
