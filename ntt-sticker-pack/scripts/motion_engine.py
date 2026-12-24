"""分层动作方案。原画同处 240×240 坐标系，只做刚体变换和原画切换。"""
import json
import math
from pathlib import Path

from PIL import Image

from prepare import finish


# 每项含建议检查的时刻和局部轨迹 (40 帧基准，dx、dy、顺时针度数)。
# 角度绕本层支点产生弧线。第 40 帧隐式回到第 0 帧。
ACTIONS = {
    'wave': ((0, 5, 9, 18, 29),
             [(0, 0, 0, 0), (5, 0, 0, 6), (9, 0, 0, -22), (13, 0, 0, 11),
              (18, 0, 0, -22), (23, 0, 0, 9), (29, 0, 0, -5), (34, 0, 0, 2)]),
    'nod': ((0, 4, 11, 17, 27),
            [(0, 0, 0, 0), (4, 0, -1, -3), (11, 0, 3, 8), (16, 0, 3, 8),
             (27, 0, -1, -2), (34, 0, 0, 1)]),
    'drink': ((0, 5, 16, 22, 35),
              [(0, 0, 0, 0), (5, 0, 1, 0), (11, 2, -6, -2), (16, 3, -10, -9),
               (22, 3, -10, -9), (28, 2, -6, -2), (35, 0, 1, 0)]),
    'run': ((0, 2, 5, 10, 15, 35),
            [(i, 0, -5 if i % 10 else 0, 0) for i in range(0, 40, 5)]),
    'run_leg': ((0, 5, 15, 25, 35),
                [(0, 0, 0, 0), (5, 0, 0, 24), (10, 0, 0, 0), (15, 0, 0, -24),
                 (20, 0, 0, 0), (25, 0, 0, 24), (30, 0, 0, 0), (35, 0, 0, -24)]),
    'lie': ((0, 5, 14, 24, 31),
            [(0, 0, 0, 0), (5, 0, -1, -2), (14, 0, 1, 14), (18, 0, 0, 12),
             (24, 0, 0, 12), (31, 0, 0, 5), (36, 0, 0, -1)]),
    'lift': ((0, 5, 13, 21, 32),
             [(0, 0, 0, 0), (5, 0, 2, 2), (13, -3, -16, -6), (17, -3, -14, -4),
              (21, -3, -14, -4), (27, -2, -9, -2), (32, 0, 1, 1)]),
    'jump': ((0, 6, 13, 23, 29),
             [(0, 0, 0, 0), (6, 0, 5, 0), (13, 0, -12, 0), (16, 0, -11, 0),
              (23, 0, 4, 0), (29, 0, -2, 0), (35, 0, 1, 0)]),
    'peek': ((0, 6, 17, 24, 36),
             [(0, 0, 0, 0), (6, 0, 6, 0), (11, 7, 1, 4), (17, 14, -4, 9),
              (24, 14, -4, 9), (30, 6, 0, 3), (36, -1, 1, -1)]),
}


def _check(ok, message):
    if not ok:
        raise ValueError(message)


def _number(n):
    return type(n) in (int, float) and -10000 <= n <= 10000


def _track(layer, count):
    motion = layer.get('motion', [[0, 0, 0, 0]])
    keys = None
    if isinstance(motion, str):
        _check(motion in ACTIONS, f'未知动作 {motion}')
        picks, points = ACTIONS[motion]
        keys = [round(t * count / 40) for t in picks]
        motion = [[round(t * count / 40), x, y, a] for t, x, y, a in points]
    _check(isinstance(motion, list) and motion, 'motion 需要动作名或非空轨迹')
    prev = -1
    for row in motion:
        _check(isinstance(row, list) and len(row) == 4 and type(row[0]) is int
               and prev < row[0] < count and all(_number(n) for n in row[1:]),
               '轨迹须按 [帧号, dx, dy, 角度] 递增，帧号须小于总帧数')
        prev = row[0]
    _check(motion[0][0] == 0, '轨迹从第 0 帧开始')
    amount = layer.get('amount', 1)
    delay = layer.get('delay', 0)
    pivot = layer.get('pivot', [120, 120])
    _check(_number(amount) and 0 < abs(amount) <= 4, 'amount 幅度应在 ±4 以内且非零')
    _check(type(delay) is int and 0 <= delay < count, 'delay 应为本周期内的整数帧数')
    _check(isinstance(pivot, list) and len(pivot) == 2 and all(_number(n) for n in pivot),
           'pivot 需要 [x, y]')
    _check('pivot' in layer or all(row[3] == 0 for row in motion), '有转动时需指定关节 pivot')
    px, py = pivot
    points = motion + [[count, *motion[0][1:]]]
    matrices = []
    for first, last in zip(points, points[1:]):
        for i in range(first[0], last[0]):
            u = (i - first[0]) / (last[0] - first[0])
            u = u * u * (3 - 2 * u)
            dx, dy, angle = (amount * (a + (b - a) * u) for a, b in zip(first[1:], last[1:]))
            c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
            matrices.append((c, s, dx + px - c * px + s * py, dy + py - s * px - c * py))
    return matrices[-delay:] + matrices[:-delay], keys if not delay else None


def _compose(parent, child):
    # 先应用子层的关节动作，再整体继承父层。多层合并后只采样一次原画。
    c, s, x, y = parent
    a, b, u, v = child
    return c*a - s*b, s*a + c*b, x + c*u - s*v, y + s*u + c*v


def _tile(image, matrix):
    """在足以容纳旋转后图层的临时画布采样，保留画布外的像素用于检测越界。"""
    c, s, x, y = matrix
    if c == 1 and s == 0 and x == round(x) and y == round(y):
        return image, round(x), round(y)
    # 240 的对角线小于 340。以旋转后的中心为原点，给双三次滤波再留两像素。
    cx, cy = x + 120*(c-s), y + 120*(s+c)
    radius = math.ceil(120 * (abs(c) + abs(s))) + 3
    left, top = math.floor(cx) - radius, math.floor(cy) - radius
    dx, dy = left - x, top - y
    inverse = (c, s, c*dx + s*dy, -s, c, -s*dx + c*dy)
    tile = image.transform((radius*2, radius*2), Image.Transform.AFFINE, inverse,
                           resample=Image.Resampling.BICUBIC)
    return tile, left, top


def _load(root, name, images):
    _check(isinstance(name, str) and name and '\\' not in name, '图层缺少 PNG 路径')
    path = Path(name)
    _check(not path.is_absolute() and '..' not in path.parts and path.suffix.lower() == '.png',
           f'素材只能用方案目录下的相对 PNG 路径 {name}')
    path = root / path
    _check(not any(p.is_symlink() for p in (path, *path.parents) if p != root and root in p.parents)
           and path.is_file(), f'找不到素材或路径含符号链接 {name}')
    if path not in images:
        try:
            with Image.open(path) as src:
                _check(src.format == 'PNG' and src.size == (240, 240) and src.n_frames == 1,
                       f'素材须为单帧 240×240 PNG {name}')
                rgba = src.convert('RGBA')
        except OSError as exc:
            raise ValueError(f'无法读取素材 {name}，{exc}') from exc
        low, high = rgba.getchannel('A').getextrema()
        _check(low == 0 and high >= 128, f'素材为空或没有透明底 {name}')
        images[path] = rgba
    return images[path]


def _states(layer, count, load):
    _check('file' in layer, '缺少 file，初始隐藏请显式写 null')
    current = None if layer['file'] is None else load(layer['file'])
    states = layer.get('states', {})
    _check(isinstance(states, dict), 'states 须按帧号指定替换原画')
    changes = {}
    for k, file in states.items():
        _check(k.isascii() and k.isdecimal() and 0 < int(k) < count and int(k) not in changes,
               f'状态切换帧号无效或重复 {k}')
        changes[int(k)] = None if file is None else load(file)
    frames = []
    for i in range(count):
        current = changes.get(i, current)
        frames.append(current)
    _check(any(pose is not None for pose in frames), '图层至少需要一张可见的 PNG 原画')
    return frames


def _preview_keys(count, nodes, preset, contacts):
    # 前一个状态的最后一帧和新状态的首帧，包括跨周期的切换。
    changes = set()
    for _, _, poses in nodes.values():
        for i, pose in enumerate(poses):
            if pose is not poses[i-1]:
                changes.update(((i-1) % count, i))
    selected = {0}

    def distance(i):
        gap = min(min(abs(i-j), count-abs(i-j)) for j in selected)
        return gap, -i

    # 优先保留稀少的接触或换画事件，密集原画只选分散的代表时刻。
    sparse, dense = sorted((contacts, changes), key=len)
    for times, limit in ((sparse, 12), (dense, 12), (preset or (), 12), (range(count), 5)):
        pending = set(times) - selected
        while pending and len(selected) < limit:
            pick = max(pending, key=distance)
            selected.add(pick)
            pending.remove(pick)
    return sorted(selected)


class Animation:
    def __init__(self, path, plan):
        _check(isinstance(plan, dict) and set(plan) <= {'count', 'fps', 'keys', 'layers'},
               '方案只接受 count、fps、keys 和 layers')
        count = self.count = plan.get('count', 40)
        _check(type(count) is int and 36 <= count <= 44 and plan.get('fps', 20) == 20,
               '帧数应为 36–44，帧率固定为 20 fps')
        layers = plan.get('layers')
        _check(isinstance(layers, list) and layers, '需要按从后到前排列的 layers 列表')
        images, nodes, worlds = {}, {}, {}
        picks = None
        contacts = set()
        allowed = {'id', 'file', 'parent', 'motion', 'pivot', 'amount', 'delay', 'states'}
        for layer in layers:
            _check(isinstance(layer, dict) and set(layer) <= allowed, f'图层参数无效，可用 {sorted(allowed)}')
            name = layer.get('id')
            _check(isinstance(name, str) and name.strip() and name not in nodes, '图层 id 为空或重复')
            parent = layer.get('parent')
            _check(parent is None or isinstance(parent, str), f'{name} 的 parent 应为图层 id')
            try:
                local, keys = _track(layer, count)
                poses = _states(layer, count, lambda file: _load(path.parent, file, images))
            except ValueError as exc:
                raise ValueError(f'{name} 层，{exc}') from exc
            picks = picks or keys
            if isinstance(layer.get('motion'), list):
                contacts.update((row[0] + layer.get('delay', 0)) % count for row in layer['motion'])
            nodes[name] = (parent, local, poses)
        _check(any(len(set(m)) > 1 or len(set(map(id, f))) > 1 for _, m, f in nodes.values()),
               '方案只有静态层，请添加局部动作和原画')
        self.keys = plan['keys'] if 'keys' in plan else _preview_keys(count, nodes, picks, contacts)
        _check(isinstance(self.keys, list) and len(self.keys) >= 5
               and all(type(i) is int and 0 <= i < count for i in self.keys)
               and self.keys[0] == 0 and self.keys == sorted(set(self.keys)),
               'keys 至少 5 帧，从 0 开始，递增且不含虚拟尾帧')
        self.files = [path, *images]

        def world(name):
            _check(name in nodes, f'找不到父图层 {name}')
            if name not in worlds:
                worlds[name] = None
                parent, local, _ = nodes[name]
                worlds[name] = (local if parent is None else
                                [_compose(a, b) for a, b in zip(world(parent), local)])
            _check(worlds[name] is not None, f'图层的 parent 形成循环 {name}')
            return worlds[name]

        self.layers = [(name, world(name), poses) for name, (_, _, poses) in nodes.items()]

    def render(self, i):
        _check(type(i) is int and 0 <= i < self.count, f'帧号应在 0–{self.count-1} 范围内')
        frame = Image.new('RGBA', (240, 240))
        for name, matrices, poses in self.layers:
            if poses[i] is None:
                continue
            tile, x, y = _tile(poses[i], matrices[i])
            box = tile.getchannel('A').point(lambda a: 255 if a >= 16 else 0).getbbox()
            _check(box and min(x+box[0], y+box[1], 240-x-box[2], 240-y-box[3]) >= 1,
                   f'第 {i:02} 帧 {name} 层越界、触边或消失，请调整支点与幅度')
            frame.alpha_composite(tile, (x, y))
        try:
            return finish(frame, 3)
        except ValueError as exc:
            raise ValueError(f'第 {i:02} 帧，{exc}') from exc


def prepare(plan_path):
    """读取并校验方案，预加载所有状态，返回可随机取帧的动画。"""
    path = Path(plan_path).absolute()
    _check(path.is_file() and not path.is_symlink(), f'缺少方案或方案是符号链接 {path}')
    path = path.resolve()
    return Animation(path, json.loads(path.read_text(encoding='utf-8')))
