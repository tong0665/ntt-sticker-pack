"""Geometry-only animation fixtures. Run with python3 -B tests/test_motion_engine.py."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image, ImageDraw

SKILL = Path(__file__).resolve().parents[1] / 'ntt-sticker-pack'
sys.path.insert(0, str(SKILL / 'scripts'))
import motion_engine as engine


class MotionEngine(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.path = self.root / 'plan.json'
        self.frame = dict(id='a', file='a.png', pivot=[120, 120], motion='wave')
        self.rect('a', (132, 116, 147, 123), 'red')

    def rect(self, name, box, color):
        image = Image.new('RGBA', (240, 240))
        ImageDraw.Draw(image).rectangle(box, fill=color)
        image.save(self.root / (name + '.png'))

    def plan(self, *layers, **kwargs):
        self.path.write_text(json.dumps(dict(layers=layers, **kwargs)), encoding='utf-8')
        return engine.prepare(self.path)

    def test_documented_plan(self):
        text = (SKILL / 'references/engine.md').read_text(encoding='utf-8')
        spec = json.loads(text.split('```json\n')[1].split('```')[0])
        for name in ('body', 'smile', 'back', 'cup', 'front', 'text', 'sip'):
            self.rect(name, (110, 130, 140, 155), 'red')
        self.path.write_text(json.dumps(spec), encoding='utf-8')
        plan = engine.prepare(str(self.path))
        self.assertEqual(plan.count, 40)
        self.assertEqual(plan.keys, [0, 5, 16, 22, 35])
        self.assertEqual(plan.files[0], self.path)
        self.assertEqual(set(plan.files), set(self.root.iterdir()) - {self.root / 'a.png'})
        self.assertEqual(len(plan.files), 8)
        self.assertEqual(plan.render(16).size, (240, 240))

    def test_documented_foam_appears_in_front_of_rim_then_disappears(self):
        text = (SKILL / 'references/engine.md').read_text(encoding='utf-8')
        spec = json.loads(text.split('```json\n')[2].split('```')[0])
        self.rect('body', (40, 100, 150, 190), 'grey')
        self.rect('cup', (110, 120, 150, 165), 'brown')
        self.rect('rim', (110, 113, 150, 125), 'black')
        self.rect('paw', (142, 141, 157, 156), 'pink')
        self.rect('text', (80, 30, 125, 50), 'purple')
        for name, top in [('low', 107), ('crest', 97), ('settle', 105)]:
            self.rect(name, (119, top, 141, 120), 'red')
        self.rect('spill', (119, 110, 141, 131), 'blue')
        self.rect('trail', (119, 122, 141, 130), 'green')
        plan = self.plan(*spec['layers'])
        self.assertEqual(plan.keys, [0, 6, 10, 11, 13, 14, 17, 18, 21, 22, 24, 25])
        self.assertEqual(len(plan.files), 11)
        for i in plan.keys + [39]:
            image = plan.render(i)
            colors = {rgba[:3] for _, rgba in image.getcolors(240*240)}
            self.assertEqual((255, 0, 0) in colors, 11 <= i < 22)
            self.assertEqual((0, 0, 255) in colors, 18 <= i < 22)
            self.assertEqual((0, 128, 0) in colors, 22 <= i < 25)
            if i in (14, 18):
                # At the tilted rim the inner foam is behind the rim and the spill in front.
                self.assertEqual(image.getpixel((126, 111))[:3], (0, 0, 0 if i == 14 else 255))

    def test_explicit_hidden_and_missing_or_blank_assets(self):
        self.rect('blank', (0, 0, 1, 1), (0, 0, 0, 0))
        for layer in [dict(states={'12': 'a.png'}), dict(file=None),
                      dict(file=None, states={'12': None}),
                      dict(file=None, states={'12': 'blank.png'}),
                      dict(file=None, states={'12': 'missing.png'}),
                      dict(file='', states={'12': 'a.png'})]:
            with self.subTest(layer=layer), self.assertRaises(ValueError):
                self.plan(self.frame, dict(id='fx', **layer))
        visible = dict(id='fx', file='a.png', states={'18': None})
        plan = self.plan(self.frame, visible)
        self.assertTrue({0, 17, 18, 39} <= set(plan.keys))

    def test_dense_keys_bounded_and_explicit_keys_preserved(self):
        fx = dict(id='fx', file=None, states={'7': 'a.png', '13': None})
        dense = dict(self.frame, motion=[[i, i % 8, 0, 0] for i in range(40)])
        plan = self.plan(dense, fx)
        self.assertLessEqual(len(plan.keys), 12)
        self.assertTrue({0, 6, 7, 12, 13} <= set(plan.keys))
        custom = dict(self.frame, delay=3, motion=[[0, 0, 0, 0], [17, 0, -5, -4]])
        self.assertIn(20, self.plan(custom, fx).keys)
        picks = [0, 2, 8, 14, 28]
        self.assertEqual(self.plan(custom, fx, keys=picks).keys, picks)

    def test_rotation_grip_occlusion_and_text(self):
        self.rect('b', (137, 117, 142, 122), 'blue')
        self.rect('c', (139, 119, 140, 120), 'green')
        self.rect('text', (80, 50, 100, 60), 'black')
        plan = self.plan(dict(id='back', file='b.png', parent='a'),
                         dict(self.frame, motion=[[0, 0, 0, 0], [10, 0, 0, 90], [30, 0, 0, -90]]),
                         dict(id='front', file='c.png', parent='a'),
                         dict(id='text', file='text.png'))
        for i, grip, near in [(0, (140, 120), (142, 120)), (10, (120, 140), (120, 142)),
                              (30, (120, 100), (120, 97))]:
            image = plan.render(i)
            self.assertEqual(image.mode, 'RGBA')
            self.assertEqual(image.getpixel(grip), (0, 128, 0, 255))
            self.assertEqual(image.getpixel(near), (255, 0, 0, 255))
            self.assertEqual(image.getpixel((80, 50)), (0, 0, 0, 255))
            self.assertEqual(image.getpixel((80, 47)), (255, 255, 255, 255))
            self.assertEqual(image.getpixel((80, 46))[3], 0)
        self.assertNotEqual(plan.render(39).tobytes(), plan.render(0).tobytes())
        with self.assertRaises(ValueError):
            plan.render(40)

    def test_state_selection_and_loop(self):
        self.rect('blink', (132, 116, 147, 123), 'blue')
        plan = self.plan(dict(id='eyes', file='a.png', states={'7': 'blink.png', '10': 'a.png'}))
        for i in (9, 0, 6, 7, 10, 39):
            self.assertEqual(plan.render(i).getpixel((140, 120))[2], 255 if 7 <= i < 10 else 0)

    def test_actions_and_delay(self):
        for action in engine.ACTIONS:
            for count in (36, 40, 44):
                plan = self.plan(dict(self.frame, motion=action), count=count)
                matrices = plan.layers[0][1]
                self.assertEqual(len(matrices), count)
                self.assertGreaterEqual(len(set(matrices)), 5)
                self.assertEqual(plan.keys, sorted(set(plan.keys)))
                self.assertLess(max(plan.keys), count)
        base = self.plan(self.frame)
        late = self.plan(dict(self.frame, delay=2))
        self.assertEqual(base.render(38).tobytes(), late.render(0).tobytes())

    def test_reject_invalid_assets_and_parameters(self):
        self.rect('blank', (0, 0, 1, 1), (0, 0, 0, 0))
        self.rect('opaque', (0, 0, 239, 239), 'blue')
        (self.root / 'link.png').symlink_to('a.png')
        for change in [dict(file=n) for n in ('gone.png', '../a.png', 'link.png', 'opaque.png', 'blank.png')] + [
            dict(motion='typo'), dict(parent='a'), dict(parent='unknown'), dict(scale=1.2),
            dict(states={'24': 'missing.png'}), dict(motion=[[1, 0, 0, 2]]), dict(pivot=None)
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.plan(dict(self.frame, **change))
        for config in [dict(keys=[0, 1, 2, 3, 40]), dict(count=45), dict(fps=18)]:
            with self.assertRaises(ValueError):
                self.plan(self.frame, **config)

    def test_detect_clipped_pixels_before_composing_and_after_stroke(self):
        # Even a disconnected mark outside the canvas must not silently disappear.
        self.rect('dots', (102, 120, 103, 123), 'red')
        with Image.open(self.root / 'dots.png') as src:
            dots = src.copy()
        dots.putpixel((200, 120), (255, 0, 0, 255))
        dots.save(self.root / 'dots.png')
        for dx in (37, 60, 1000):
            plan = self.plan(dict(id='dots', file='dots.png', motion=[[0, 0, 0, 0], [7, dx, 0, 0]]))
            with self.assertRaisesRegex(ValueError, '07'):
                plan.render(7)


if __name__ == '__main__':
    unittest.main(verbosity=2)
