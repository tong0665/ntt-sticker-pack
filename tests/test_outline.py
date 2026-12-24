"""Compare scanline exterior filling with the original Pillow flood fill."""
import random
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageOps

SKILL = Path(__file__).resolve().parents[1] / 'ntt-sticker-pack'
sys.path.insert(0, str(SKILL / 'scripts'))
import prepare


def old_outside(mask):
    padded = ImageOps.expand(mask, 1)
    ImageDraw.floodfill(padded, (0, 0), 128)
    return padded.crop((1, 1, mask.width+1, mask.height+1)).point(lambda p: 255 if p == 128 else 0)


class Outline(unittest.TestCase):
    def same_pixels(self, src, radii=(0, 1, 2, 3)):
        original = src.tobytes()
        for radius in radii:
            with patch.object(prepare, '_outside', old_outside):
                before = prepare.outline(src, radius)
            after = prepare.outline(src, radius)
            self.assertEqual(after.mode, before.mode)
            self.assertEqual(after.size, before.size)
            self.assertEqual(after.tobytes(), before.tobytes())
            self.assertEqual(src.tobytes(), original)

    def test_diagonal_gap_and_cavity(self):
        src = Image.new('RGBA', (13, 17))
        pen = ImageDraw.Draw(src)
        pen.rectangle((1, 2, 11, 15), outline='black')
        pen.point((1, 2), (0, 0, 0, 0))
        self.same_pixels(src)
        self.assertEqual(prepare.outline(src, 3).getpixel((2, 3))[3], 0)
        pen.point((2, 2), (0, 0, 0, 0))
        self.same_pixels(src)
        self.assertEqual(prepare.outline(src, 3).getpixel((2, 3))[3], 255)

    def test_edges_narrow_dimensions_and_alpha_threshold(self):
        for size in ((1, 1), (7, 1), (1, 7), (11, 32)):
            for alpha in (0, 255):
                self.same_pixels(Image.new('RGBA', size, (14, 53, 70, alpha)))
        src = Image.new('RGBA', (32, 49))
        pen = ImageDraw.Draw(src)
        for x, alpha in enumerate((1, 16, 24, 100, 127, 128, 129, 255)):
            pen.rectangle((4*x, 0, 4*x+2, 48), fill=(82, 50, 120, alpha))
        pen.line((0, 23, 31, 23), fill='red')
        self.same_pixels(src)

    def test_all_binary_3x3_and_random_masks(self):
        for bits in range(512):
            data = bytes(255 if bits >> i & 1 else 0 for i in range(9))
            mask = Image.frombytes('L', (3, 3), data)
            self.assertEqual(prepare._outside(mask).tobytes(), old_outside(mask).tobytes())
        rng = random.Random(7)
        for p in (0.01, 0.1, 0.33, 0.5, 0.8, 0.99):
            for _ in range(10):
                size = rng.randint(2, 60), rng.randint(2, 60)
                data = bytes(255 if rng.random() < p else 0 for _ in range(size[0]*size[1]))
                mask = Image.frombytes('L', size, data)
                self.assertEqual(prepare._outside(mask).tobytes(), old_outside(mask).tobytes())

    def test_reference_artwork(self):
        for name in ('start.png', 'duck.png', 'pop.png', 'sign.gif'):
            with Image.open(SKILL / 'assets/motion' / name) as src:
                if name.endswith('.gif'):
                    src.seek(13)
                self.same_pixels(src.convert('RGBA'), (3,))


if __name__ == '__main__':
    unittest.main(verbosity=2)
