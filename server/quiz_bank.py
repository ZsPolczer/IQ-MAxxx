"""Question bank for the IQ MOG quiz.

Most questions come from templates, so the stream never runs out. A curated
set covers logic, odd-one-out, and spatial items, and Raven matrix puzzles are
generated with inline SVG tiles. Every question has four options; ``answer``
is the index (0-3) of the correct option.

The IQ theme is fictional. These items are cognitive games, not a validated
test.
"""

from __future__ import annotations

import random
from collections import deque
from typing import Deque, Dict, Iterable, List, Optional, Sequence, Tuple

OPTION_LETTERS = ("A", "B", "C", "D")

CATEGORIES: Dict[str, Dict[str, str]] = {
    "math": {"label": "MATH", "emoji": "🧮", "color": "#60a5fa"},
    "sequence": {"label": "SEQUENCE", "emoji": "🔢", "color": "#a78bfa"},
    "logic": {"label": "LOGIC", "emoji": "🧠", "color": "#22d3ee"},
    "odd": {"label": "ODD ONE OUT", "emoji": "👁️", "color": "#f59e0b"},
    "spatial": {"label": "SPATIAL", "emoji": "📐", "color": "#34d399"},
    "matrix": {"label": "RAVEN MATRIX", "emoji": "🧩", "color": "#f472b6"},
}


# --------------------------------------------------------------------- helpers
def _build_options(
    rng: random.Random, correct: str, distractors: Iterable[str]
) -> Tuple[List[str], int]:
    """Shuffle the correct answer into four unique options."""
    correct = str(correct)
    pool: List[str] = []
    for item in distractors:
        text = str(item)
        if text and text != correct and text not in pool:
            pool.append(text)
    if len(pool) < 3:
        raise ValueError(f"question needs 3 distinct distractors: {correct!r}")
    options = pool[:3] + [correct]
    rng.shuffle(options)
    return options, options.index(correct)


def _num_distractors(answer: int, rng: random.Random, spread: int = 8) -> List[int]:
    """Return three plausible wrong numbers near ``answer``."""
    candidates: List[int] = []
    for delta in range(1, max(2, spread) + 1):
        candidates.extend([answer - delta, answer + delta])
    rng.shuffle(candidates)
    out: List[int] = []
    for value in candidates:
        if value >= 0 and value != answer and value not in out:
            out.append(value)
        if len(out) == 3:
            break
    return out


def _mc(
    rng: random.Random,
    prompt: str,
    correct,
    distractors: Iterable,
    explanation: str = "",
) -> dict:
    options, answer = _build_options(
        rng, str(correct), [str(d) for d in distractors]
    )
    return {
        "prompt": prompt,
        "options": options,
        "answer": answer,
        "explanation": explanation,
    }


def _seq_prompt(terms: Sequence[int]) -> str:
    return ", ".join(str(t) for t in terms) + ", ?"


# ------------------------------------------------------------- math generators
def _gen_add2(rng: random.Random) -> dict:
    a = rng.randint(27, 98)
    b = rng.randint(24, 89)
    total = a + b
    return _mc(
        rng, f"{a} + {b} = ?", total, _num_distractors(total, rng, 11),
        f"{a} + {b} = {total}.",
    )


def _gen_sub2(rng: random.Random) -> dict:
    a = rng.randint(52, 148)
    b = rng.randint(24, a - 17)
    diff = a - b
    return _mc(
        rng, f"{a} − {b} = ?", diff, _num_distractors(diff, rng, 11),
        f"{a} − {b} = {diff}.",
    )


def _gen_mul(rng: random.Random) -> dict:
    a = rng.randint(13, 29)
    b = rng.randint(4, 9)
    prod = a * b
    return _mc(
        rng, f"{a} × {b} = ?", prod, _num_distractors(prod, rng, 9),
        f"{a} × {b} = {prod}.",
    )


def _gen_div(rng: random.Random) -> dict:
    b = rng.randint(6, 12)
    q = rng.randint(8, 19)
    a = b * q
    return _mc(
        rng, f"{a} ÷ {b} = ?", q, _num_distractors(q, rng, 6),
        f"{a} ÷ {b} = {q}.",
    )


def _gen_missing(rng: random.Random) -> dict:
    a = rng.randint(24, 78)
    x = rng.randint(26, 89)
    total = a + x
    return _mc(
        rng, f"{a} + ? = {total}", x, _num_distractors(x, rng, 10),
        f"{total} − {a} = {x}.",
    )


def _gen_percent(rng: random.Random) -> dict:
    percent = rng.choice([15, 20, 25, 35, 40, 45, 55, 60, 65, 75, 85])
    base = rng.choice([40, 60, 80, 120, 160, 200, 240, 280, 320])
    value = base * percent // 100
    return _mc(
        rng, f"What is {percent}% of {base}?", value,
        _num_distractors(value, rng, 14), f"{percent}% of {base} = {value}.",
    )


def _gen_average(rng: random.Random) -> dict:
    avg = rng.randint(14, 48)
    d1 = rng.randint(3, 11)
    d2 = rng.randint(3, 12)
    nums = [avg + d1, avg - d2, avg + (d2 - d1)]
    if min(nums) < 1 or len(set(nums)) < 3:
        nums = [avg - 7, avg + 2, avg + 5]
    rng.shuffle(nums)
    total = sum(nums)
    return _mc(
        rng,
        f"What is the average of {nums[0]}, {nums[1]}, and {nums[2]}?",
        avg,
        _num_distractors(avg, rng, 7),
        f"The numbers add up to {total}. {total} ÷ 3 = {avg}.",
    )


def _gen_power(rng: random.Random) -> dict:
    a = rng.randint(13, 25)
    sq = a * a
    return _mc(
        rng, f"What is {a}² ?", sq, _num_distractors(sq, rng, 18),
        f"{a} × {a} = {sq}.",
    )


def _gen_cube(rng: random.Random) -> dict:
    a = rng.randint(3, 8)
    cube = a * a * a
    return _mc(
        rng, f"What is {a}³ ?", cube, _num_distractors(cube, rng, 18),
        f"{a} × {a} × {a} = {cube}.",
    )


def _gen_twostep(rng: random.Random) -> dict:
    a = rng.randint(12, 29)
    b = rng.randint(4, 9)
    c = rng.randint(17, 69)
    total = a * b + c
    return _mc(
        rng, f"{a} × {b} + {c} = ?", total, _num_distractors(total, rng, 12),
        f"{a} × {b} = {a * b}. {a * b} + {c} = {total}.",
    )


def _gen_linear(rng: random.Random) -> dict:
    a = rng.randint(3, 9)
    x = rng.randint(3, 12)
    b = rng.randint(5, 39)
    total = a * x + b
    return _mc(
        rng,
        f"If {a}x + {b} = {total}, what is x?",
        x,
        [x + 1, x - 1, x + 2],
        f"{a}x = {total} − {b} = {a * x}, so x = {x}.",
    )


def _gen_fraction(rng: random.Random) -> dict:
    den = rng.choice([3, 4, 5, 6, 8])
    num = rng.randint(2, den - 1)
    whole = den * rng.randint(6, 18)
    value = whole * num // den
    return _mc(
        rng,
        f"What is {num}/{den} of {whole}?",
        value,
        [value + 1, value - 1, value + num],
        f"{whole} ÷ {den} = {whole // den}. {whole // den} × {num} = {value}.",
    )


# --------------------------------------------------------- sequence generators
def _gen_arith(rng: random.Random) -> dict:
    start = rng.randint(4, 24)
    step = rng.randint(6, 17)
    terms = [start + step * i for i in range(5)]
    nxt = terms[-1] + step
    return _mc(
        rng, _seq_prompt(terms), nxt, _num_distractors(nxt, rng, step + 4),
        f"Each step adds {step}.",
    )


def _gen_geo(rng: random.Random) -> dict:
    start = rng.randint(2, 6)
    ratio = rng.choice([2, 3, 4])
    terms = [start * ratio ** i for i in range(4)]
    nxt = terms[-1] * ratio
    spread = max(12, nxt // 25)
    return _mc(
        rng, _seq_prompt(terms), nxt, _num_distractors(nxt, rng, spread),
        f"Each step multiplies by {ratio}.",
    )


def _gen_alternating(rng: random.Random) -> dict:
    start = rng.randint(12, 30)
    up = rng.randint(7, 14)
    down = rng.randint(2, up - 2)
    terms = [start]
    for i in range(4):
        terms.append(terms[-1] + (up if i % 2 == 0 else -down))
    nxt = terms[-1] + up
    return _mc(
        rng, _seq_prompt(terms), nxt, _num_distractors(nxt, rng, 8),
        f"The pattern alternates: +{up}, −{down}.",
    )


def _gen_squares(rng: random.Random) -> dict:
    n = rng.randint(3, 10)
    terms = [(n + i) ** 2 for i in range(4)]
    nxt = (n + 4) ** 2
    spread = max(12, nxt // 12)
    return _mc(
        rng, _seq_prompt(terms), nxt, _num_distractors(nxt, rng, spread),
        f"These are square numbers: {n}², {n + 1}², {n + 2}², {n + 3}², {n + 4}².",
    )


def _gen_incr(rng: random.Random) -> dict:
    start = rng.randint(4, 16)
    d0 = rng.randint(3, 8)
    terms = [start]
    for step in range(d0, d0 + 4):
        terms.append(terms[-1] + step)
    nxt = terms[-1] + (d0 + 4)
    return _mc(
        rng, _seq_prompt(terms), nxt, _num_distractors(nxt, rng, 12),
        f"The steps grow: +{d0}, +{d0 + 1}, +{d0 + 2}, +{d0 + 3}, +{d0 + 4}.",
    )


def _gen_fib(rng: random.Random) -> dict:
    a = rng.randint(2, 8)
    b = rng.randint(a + 1, 15)
    terms = [a, b]
    for _ in range(3):
        terms.append(terms[-1] + terms[-2])
    nxt = terms[-1] + terms[-2]
    spread = max(10, nxt // 12)
    return _mc(
        rng, _seq_prompt(terms), nxt, _num_distractors(nxt, rng, spread),
        "Each term is the sum of the two before it.",
    )


def _gen_double_plus(rng: random.Random) -> dict:
    x = rng.randint(3, 9)
    terms = [x]
    for _ in range(3):
        terms.append(terms[-1] * 2 + 1)
    nxt = terms[-1] * 2 + 1
    return _mc(
        rng, _seq_prompt(terms), nxt, _num_distractors(nxt, rng, 18),
        "Each term is double the one before, plus 1.",
    )


def _gen_quadratic(rng: random.Random) -> dict:
    start = rng.randint(2, 7)
    terms = [(start + i) * (start + i + 1) for i in range(4)]
    nxt = (start + 4) * (start + 5)
    return _mc(
        rng, _seq_prompt(terms), nxt, _num_distractors(nxt, rng, 16),
        "Each term is n × (n + 1) for n = "
        f"{start}, {start + 1}, {start + 2}, {start + 3}, {start + 4}.",
    )


def _gen_interleave(rng: random.Random) -> dict:
    a0 = rng.randint(3, 12)
    da = rng.randint(3, 8)
    db = rng.randint(4, 10)
    b0 = a0 + rng.randint(6, 14)
    terms = [a0, b0]
    a, b = a0, b0
    for _ in range(2):
        a += da
        terms.append(a)
        b += db
        terms.append(b)
    nxt = a + da
    return _mc(
        rng, _seq_prompt(terms), nxt, _num_distractors(nxt, rng, 10),
        f"The sequence alternates two rules: add {da} on odd places and add {db} "
        f"on even places. The next term is {nxt}.",
    )


def _gen_triple_minus(rng: random.Random) -> dict:
    x = rng.randint(2, 7)
    terms = [x]
    for _ in range(3):
        terms.append(terms[-1] * 3 - 1)
    nxt = terms[-1] * 3 - 1
    return _mc(
        rng, _seq_prompt(terms), nxt, _num_distractors(nxt, rng, max(18, nxt // 8)),
        "Each term is triple the one before, minus 1.",
    )


MATH_EASY = [
    _gen_add2, _gen_sub2, _gen_mul, _gen_div, _gen_missing,
    _gen_percent, _gen_average, _gen_linear, _gen_fraction,
]
MATH_HARD = [
    _gen_percent, _gen_average, _gen_power, _gen_cube, _gen_twostep,
    _gen_linear, _gen_fraction,
]
SEQ_EASY = [
    _gen_arith, _gen_geo, _gen_alternating, _gen_squares, _gen_incr,
    _gen_interleave,
]
SEQ_HARD = [
    _gen_squares, _gen_incr, _gen_fib, _gen_double_plus, _gen_quadratic,
    _gen_triple_minus, _gen_interleave,
]


# ------------------------------------------------------------------ SVG figures
def _svg(inner: str, height: int = 150) -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 %d" '
        'role="img" aria-label="Question figure"><g fill="none" '
        'stroke="#e2e8f0" stroke-width="4" stroke-linecap="round" '
        'stroke-linejoin="round">%s</g></svg>'
    ) % (height, inner)


def _grid_figure(
    rows: int,
    cols: int,
    shaded: Sequence[Tuple[int, int]],
    cell: int = 34,
    height: int = 150,
) -> str:
    width = cols * cell
    grid_h = rows * cell
    x0 = (320 - width) // 2
    y0 = (height - grid_h) // 2
    shaded_set = set(shaded)
    parts: List[str] = []
    for r in range(rows):
        for c in range(cols):
            fill = "#38bdf8" if (r, c) in shaded_set else "#0f172a"
            parts.append(
                f'<rect x="{c * cell + 2}" y="{r * cell + 2}" '
                f'width="{cell - 4}" height="{cell - 4}" rx="4" fill="{fill}" '
                f'stroke="#cbd5e1" stroke-width="2"/>'
            )
    return _svg(f'<g transform="translate({x0},{y0})">{"".join(parts)}</g>', height)


def _arrow_figure() -> str:
    """Three frames turning clockwise (up, right, down), then a '?' frame."""
    parts: List[str] = []
    box = 66
    gap = 10
    x0 = 13
    cy = 75
    for i, deg in enumerate((0, 90, 180)):
        x = x0 + i * (box + gap)
        cx = x + box // 2
        parts.append(
            f'<rect x="{x}" y="{cy - box // 2}" width="{box}" height="{box}" '
            f'rx="12" fill="#0f172a" stroke="#334155" stroke-width="2"/>'
        )
        parts.append(
            f'<g transform="translate({cx},{cy}) rotate({deg})">'
            f'<path d="M0,18 L0,-18 M-10,-8 L0,-18 L10,-8" '
            f'stroke="#38bdf8" stroke-width="6"/></g>'
        )
    qx = x0 + 3 * (box + gap)
    parts.append(
        f'<rect x="{qx}" y="{cy - box // 2}" width="{box}" height="{box}" '
        f'rx="12" fill="#111a2e" stroke="#f59e0b" stroke-width="3" '
        f'stroke-dasharray="8 6"/>'
    )
    parts.append(
        f'<text x="{qx + box // 2}" y="{cy + 15}" font-family="Arial, sans-serif" '
        f'font-size="42" font-weight="700" fill="#f59e0b" stroke="none" '
        f'text-anchor="middle">?</text>'
    )
    return _svg("".join(parts), 150)


def _single_arrow_figure() -> str:
    parts = [
        '<rect x="124" y="39" width="72" height="72" rx="12" fill="#0f172a" '
        'stroke="#334155" stroke-width="2"/>',
        '<g transform="translate(160,75) rotate(90)"><path '
        'd="M0,18 L0,-18 M-10,-8 L0,-18 L10,-8" stroke="#38bdf8" '
        'stroke-width="6"/></g>',
    ]
    return _svg("".join(parts), 150)


def _triangle_figure() -> str:
    parts = [
        '<path d="M160,18 L68,124 L252,124 Z" fill="#0f172a"/>',
        '<path d="M160,18 L160,124" stroke="#38bdf8"/>',
    ]
    return _svg("".join(parts), 150)


# ------------------------------------------------------------ Raven matrices
MATRIX_SHAPES = ("circle", "square", "triangle", "diamond", "hexagon", "plus")
MATRIX_COLORS = ("#38bdf8", "#a78bfa", "#f472b6", "#fbbf24", "#34d399", "#fb7185")
MATRIX_STYLES = ("solid", "ring", "soft")
MATRIX_PROMPTS = (
    "Which tile completes the matrix?",
    "Find the missing tile in the pattern.",
    "Which option fits the empty cell?",
    "Complete the 3×3 pattern.",
)


def _matrix_paint(color: str, style: str, width: int = 5) -> str:
    if style == "solid":
        return (
            f'fill="{color}" stroke="{color}" stroke-width="{width}" '
            'stroke-linejoin="round" stroke-linecap="round"'
        )
    if style == "ring":
        return (
            f'fill="none" stroke="{color}" stroke-width="{width + 1}" '
            'stroke-linejoin="round" stroke-linecap="round"'
        )
    return (
        f'fill="{color}" fill-opacity="0.45" stroke="{color}" '
        f'stroke-width="{width}" stroke-linejoin="round" stroke-linecap="round"'
    )


def _shape_markup(shape: str, cx: float, cy: float, r: float, paint: str) -> str:
    if shape == "circle":
        return f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" {paint}/>'
    if shape == "square":
        s = r * 0.86
        return (
            f'<rect x="{cx - s:.1f}" y="{cy - s:.1f}" width="{2 * s:.1f}" '
            f'height="{2 * s:.1f}" rx="{r * 0.18:.1f}" {paint}/>'
        )
    if shape == "triangle":
        return (
            f'<path d="M{cx:.1f},{cy - r:.1f} L{cx + r * 0.92:.1f},'
            f'{cy + r * 0.76:.1f} L{cx - r * 0.92:.1f},{cy + r * 0.76:.1f} Z" {paint}/>'
        )
    if shape == "diamond":
        return (
            f'<path d="M{cx:.1f},{cy - r:.1f} L{cx + r:.1f},{cy:.1f} '
            f'L{cx:.1f},{cy + r:.1f} L{cx - r:.1f},{cy:.1f} Z" {paint}/>'
        )
    if shape == "hexagon":
        points = [
            (1, 0), (0.5, -0.866), (-0.5, -0.866),
            (-1, 0), (-0.5, 0.866), (0.5, 0.866),
        ]
        pts = " ".join(f"{cx + px * r:.1f},{cy + py * r:.1f}" for px, py in points)
        return f'<polygon points="{pts}" {paint}/>'
    # plus sign
    k = 0.34 * r
    return (
        f'<path d="M{cx - k:.1f},{cy - r:.1f} H{cx + k:.1f} V{cy - k:.1f} '
        f'H{cx + r:.1f} V{cy + k:.1f} H{cx + k:.1f} V{cy + r:.1f} '
        f'H{cx - k:.1f} V{cy + k:.1f} H{cx - r:.1f} V{cy - k:.1f} '
        f'H{cx - k:.1f} Z" {paint}/>'
    )


def _matrix_inner(spec: dict, cx: float, cy: float, r: float) -> str:
    kind = spec.get("kind", "shape")
    color = spec.get("color", "#38bdf8")
    style = spec.get("style", "solid")
    if kind == "shape":
        return _shape_markup(spec["shape"], cx, cy, r, _matrix_paint(color, style))
    if kind == "arrow":
        deg = spec.get("rotate", 0)
        paint = _matrix_paint(color, style, 4)
        return (
            f'<g transform="translate({cx:.1f},{cy:.1f}) rotate({deg})">'
            f'<path d="M0,{-r:.1f} L{r * 0.64:.1f},{-r * 0.06:.1f} '
            f'L{r * 0.26:.1f},{-r * 0.06:.1f} L{r * 0.26:.1f},{r * 0.9:.1f} '
            f'L{-r * 0.26:.1f},{r * 0.9:.1f} L{-r * 0.26:.1f},{-r * 0.06:.1f} '
            f'L{-r * 0.64:.1f},{-r * 0.06:.1f} Z" {paint}/></g>'
        )
    if kind == "shape_dots":
        paint = _matrix_paint(color, "ring", 4)
        parts = [_shape_markup(spec["shape"], cx, cy - r * 0.3, r * 0.62, paint)]
        dots = max(1, min(3, int(spec.get("dots", 1))))
        dot_r = max(2.6, r * 0.145)
        gap = r * 0.44
        row_y = cy + r * 0.68
        start_x = cx - gap * (dots - 1) / 2
        for i in range(dots):
            parts.append(
                f'<circle cx="{start_x + gap * i:.1f}" cy="{row_y:.1f}" '
                f'r="{dot_r:.1f}" fill="{color}"/>'
            )
        return "".join(parts)
    if kind == "size":
        scale = float(spec.get("scale", 1.0))
        return _shape_markup(
            spec["shape"], cx, cy, r * scale, _matrix_paint(color, style)
        )
    return ""


def _matrix_figure(cells: Sequence[Sequence[Optional[dict]]]) -> str:
    cell = 72
    gap = 10
    x0 = (320 - (3 * cell + 2 * gap)) // 2
    y0 = 8
    parts: List[str] = []
    for r, row in enumerate(cells):
        for c, spec in enumerate(row):
            x = x0 + c * (cell + gap)
            y = y0 + r * (cell + gap)
            if spec is None:
                parts.append(
                    f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="15" '
                    'fill="#0d1730" stroke="#f59e0b" stroke-width="3" '
                    'stroke-dasharray="7 6"/>'
                )
                parts.append(
                    f'<text x="{x + cell / 2}" y="{y + cell / 2 + 14}" '
                    'text-anchor="middle" font-family="Sora, Segoe UI, Arial, sans-serif" '
                    'font-size="38" font-weight="800" fill="#fbbf24">?</text>'
                )
            else:
                parts.append(
                    f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="15" '
                    'fill="#0a142b" stroke="#2b3f6b" stroke-width="2"/>'
                )
                parts.append(_matrix_inner(spec, x + cell / 2, y + cell / 2, 20))
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 252" '
        'role="img" aria-label="3 by 3 matrix puzzle with one missing tile">'
        + "".join(parts)
        + "</svg>"
    )


def _matrix_option_svg(spec: dict, label: str = "") -> str:
    aria = f"Answer tile {label}" if label else "Answer tile"
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" '
        f'role="img" aria-label="{aria}">'
        '<rect x="3" y="3" width="94" height="94" rx="19" fill="#0a142b" '
        'stroke="#2f4575" stroke-width="2"/>'
        + _matrix_inner(spec, 50, 50, 26)
        + "</svg>"
    )


def _matrix_question(
    rng: random.Random,
    cells: Sequence[Sequence[Optional[dict]]],
    correct: dict,
    distractors: Sequence[dict],
    explanation: str,
) -> dict:
    labelled = [("correct", correct)] + [
        (f"d{i}", item) for i, item in enumerate(distractors)
    ]
    rng.shuffle(labelled)
    answer = next(i for i, (tag, _) in enumerate(labelled) if tag == "correct")
    option_images = [
        _matrix_option_svg(spec, OPTION_LETTERS[i])
        for i, (_, spec) in enumerate(labelled)
    ]
    return {
        "prompt": rng.choice(MATRIX_PROMPTS),
        "options": [f"Tile {OPTION_LETTERS[i]}" for i in range(4)],
        "answer": answer,
        "explanation": explanation,
        "image": _matrix_figure(cells),
        "option_images": option_images,
    }


def _gen_raven_matrix(rng: random.Random) -> dict:
    """Build a 3x3 Raven-style matrix with four visual answer tiles."""
    kind = rng.choice(("shape_style", "shape_dots", "arrow", "size_style"))
    color = rng.choice(MATRIX_COLORS)

    if kind == "shape_style":
        shapes = rng.sample(MATRIX_SHAPES, 3)
        cells: List[List[Optional[dict]]] = []
        for r in range(3):
            row: List[Optional[dict]] = []
            for c in range(3):
                if r == 2 and c == 2:
                    row.append(None)
                    continue
                row.append(
                    {
                        "kind": "shape",
                        "shape": shapes[(r + c) % 3],
                        "color": color,
                        "style": MATRIX_STYLES[r],
                    }
                )
            cells.append(row)
        correct = {
            "kind": "shape", "shape": shapes[1], "color": color, "style": "soft"
        }
        distractors = [
            {"kind": "shape", "shape": shapes[0], "color": color, "style": "soft"},
            {"kind": "shape", "shape": shapes[2], "color": color, "style": "soft"},
            {"kind": "shape", "shape": shapes[1], "color": color, "style": "solid"},
        ]
        explanation = (
            "Each row and column has all three shapes once. "
            "The style changes down the rows: solid, outline, soft. "
            "The missing tile is the soft shape that fits the last row and column."
        )
        return _matrix_question(rng, cells, correct, distractors, explanation)

    if kind == "shape_dots":
        shapes = rng.sample(MATRIX_SHAPES, 3)
        cells = []
        for r in range(3):
            row = []
            for c in range(3):
                if r == 2 and c == 2:
                    row.append(None)
                    continue
                row.append(
                    {
                        "kind": "shape_dots",
                        "shape": shapes[(r + c) % 3],
                        "color": color,
                        "dots": ((r + 2 * c) % 3) + 1,
                    }
                )
            cells.append(row)
        correct = {
            "kind": "shape_dots", "shape": shapes[1], "color": color, "dots": 1
        }
        distractors = [
            {"kind": "shape_dots", "shape": shapes[1], "color": color, "dots": 2},
            {"kind": "shape_dots", "shape": shapes[1], "color": color, "dots": 3},
            {"kind": "shape_dots", "shape": shapes[0], "color": color, "dots": 1},
        ]
        explanation = (
            "Each row and column has all three shapes once, and the dots show "
            "1, 2, and 3 once. The missing tile has the right shape and 1 dot."
        )
        return _matrix_question(rng, cells, correct, distractors, explanation)

    if kind == "arrow":
        base = rng.choice((0, 90, 180, 270))
        cells = []
        for r in range(3):
            row = []
            for c in range(3):
                if r == 2 and c == 2:
                    row.append(None)
                    continue
                row.append(
                    {
                        "kind": "arrow",
                        "color": color,
                        "style": MATRIX_STYLES[r],
                        "rotate": (base + (r + c) * 90) % 360,
                    }
                )
            cells.append(row)
        correct = {"kind": "arrow", "color": color, "style": "soft", "rotate": base}
        distractors = [
            {
                "kind": "arrow",
                "color": color,
                "style": "soft",
                "rotate": (base + step * 90) % 360,
            }
            for step in (1, 2, 3)
        ]
        explanation = (
            "The arrow turns 90° clockwise from left to right and from top to bottom. "
            "The style changes down the rows: solid, outline, soft. "
            "The missing tile is the soft arrow with the starting direction."
        )
        return _matrix_question(rng, cells, correct, distractors, explanation)

    # size_style: shapes grow left to right; style changes down the rows.
    shape = rng.choice(MATRIX_SHAPES)
    scales = (0.58, 0.78, 1.0)
    cells = []
    for r in range(3):
        row = []
        for c in range(3):
            if r == 2 and c == 2:
                row.append(None)
                continue
            row.append(
                {
                    "kind": "size",
                    "shape": shape,
                    "color": color,
                    "style": MATRIX_STYLES[r],
                    "scale": scales[c],
                }
            )
        cells.append(row)
    correct = {
        "kind": "size", "shape": shape, "color": color, "style": "soft", "scale": 1.0
    }
    distractors = [
        {"kind": "size", "shape": shape, "color": color, "style": "soft", "scale": 0.58},
        {"kind": "size", "shape": shape, "color": color, "style": "soft", "scale": 0.78},
        {"kind": "size", "shape": shape, "color": color, "style": "solid", "scale": 1.0},
    ]
    explanation = (
        "The shape grows from left to right. The style changes down the rows: "
        "solid, outline, soft. The missing tile is the large soft shape."
    )
    return _matrix_question(rng, cells, correct, distractors, explanation)


# --------------------------------------------------------------- curated items
LOGIC_ITEMS: List[dict] = [
    {
        "prompt": "Tom is taller than Ana. Ana is taller than Ben. Who is the shortest?",
        "correct": "Ben",
        "distractors": ["Tom", "Ana", "Cannot tell"],
        "explanation": "Ben is shorter than Ana, and Ana is shorter than Tom.",
    },
    {
        "prompt": "All cats are animals. Some animals are black. Which must be true?",
        "correct": "All cats are animals",
        "distractors": [
            "Some cats are black",
            "All animals are cats",
            "No cats are black",
        ],
        "explanation": "Only the first statement is guaranteed. The black animals may not be cats.",
    },
    {
        "prompt": "If today is Wednesday, what day was it 3 days ago?",
        "correct": "Sunday",
        "distractors": ["Monday", "Tuesday", "Saturday"],
        "explanation": "Two days back is Monday, three days back is Sunday.",
    },
    {
        "prompt": "A bat and a ball cost $1.10 in total. The bat costs $1.00 more than the ball. How much does the ball cost?",
        "correct": "$0.05",
        "distractors": ["$0.10", "$0.15", "$1.00"],
        "explanation": "$0.05 + $1.05 = $1.10. The ball is 5 cents.",
        "hard": True,
    },
    {
        "prompt": "If 5 machines take 5 minutes to make 5 widgets, how long do 100 machines take to make 100 widgets?",
        "correct": "5 minutes",
        "distractors": ["100 minutes", "20 minutes", "1 minute"],
        "explanation": "Each machine makes one widget in 5 minutes. They work at the same time.",
        "hard": True,
    },
    {
        "prompt": "Mia is older than Leo. Leo is older than Ava. Ava is older than Sam. Who is the oldest?",
        "correct": "Mia",
        "distractors": ["Sam", "Ava", "Leo"],
        "explanation": "Mia is older than Leo, Leo is older than Ava, and Ava is older than Sam.",
    },
    {
        "prompt": "A farmer has 17 sheep. All but 9 run away. How many are left?",
        "correct": "9",
        "distractors": ["8", "17", "7"],
        "explanation": "\"All but 9\" means 9 stay and the rest run away.",
        "hard": True,
    },
    {
        "prompt": "Some Bloops are Zinks. All Zinks are Razzies. Which must be true?",
        "correct": "Some Bloops are Razzies",
        "distractors": [
            "All Bloops are Razzies",
            "No Bloops are Razzies",
            "All Razzies are Bloops",
        ],
        "explanation": "The Bloops that are Zinks must also be Razzies.",
        "hard": True,
    },
    {
        "prompt": "You are in a race and you pass the person in second place. What place are you in now?",
        "correct": "Second",
        "distractors": ["First", "Third", "Last"],
        "explanation": "You take the place of the runner you passed, so you are second.",
    },
    {
        "prompt": "A clock shows exactly 3:00. What is the angle between the hour and minute hands?",
        "correct": "90 degrees",
        "distractors": ["45 degrees", "60 degrees", "180 degrees"],
        "explanation": "Each hour on the clock face is 30 degrees. 3 × 30 = 90.",
        "hard": True,
    },
    {
        "prompt": "No reptiles are mammals. All snakes are reptiles. Which must be true?",
        "correct": "No snakes are mammals",
        "distractors": [
            "All snakes are mammals",
            "Some snakes are mammals",
            "All mammals are reptiles",
        ],
        "explanation": "Snakes are reptiles, and no reptile is a mammal.",
    },
    {
        "prompt": "On a shelf, A is left of B. C is right of B. D is left of A. Which one is leftmost?",
        "correct": "D",
        "distractors": ["A", "B", "C"],
        "explanation": "The order from left to right is D, A, B, C.",
    },
    {
        "prompt": "A snail climbs 3 m up a wall each day and slips 2 m down each night. The wall is 10 m tall. On which day does it reach the top?",
        "correct": "Day 8",
        "distractors": ["Day 7", "Day 9", "Day 10"],
        "explanation": "After 7 nights it is at 7 m. On day 8 it climbs 3 m and reaches 10 m.",
        "hard": True,
    },
    {
        "prompt": "Today is Thursday. What day of the week will it be 100 days from now?",
        "correct": "Saturday",
        "distractors": ["Friday", "Sunday", "Monday"],
        "explanation": "100 = 14 × 7 + 2. Two days after Thursday is Saturday.",
        "hard": True,
    },
    {
        "prompt": "If 3 cats catch 3 mice in 3 minutes, how many cats catch 9 mice in 9 minutes?",
        "correct": "3",
        "distractors": ["9", "6", "12"],
        "explanation": "Each cat catches 1 mouse in 3 minutes. In 9 minutes each cat catches 3 mice, so 3 cats catch 9 mice.",
        "hard": True,
    },
    {
        "prompt": "A father is 4 times as old as his son. In 20 years, he will be twice as old as his son. How old is the son now?",
        "correct": "10",
        "distractors": ["8", "12", "15"],
        "explanation": "If the son is 10, the father is 40. In 20 years they are 30 and 60: the father is twice as old.",
        "hard": True,
    },
    {
        "prompt": "How many times does the digit 9 appear in the numbers from 1 to 100?",
        "correct": "20",
        "distractors": ["18", "19", "21"],
        "explanation": "It appears 10 times in the ones place and 10 times in the tens place. 99 has two 9s, so the total is 20.",
        "hard": True,
    },
]

ODD_ITEMS: List[dict] = [
    {
        "prompt": "Which number does not belong? 2, 4, 8, 9",
        "correct": "9",
        "distractors": ["2", "4", "8"],
        "explanation": "2, 4, and 8 are even. 9 is odd.",
    },
    {
        "prompt": "Which number does not belong? 3, 5, 7, 9",
        "correct": "9",
        "distractors": ["3", "5", "7"],
        "explanation": "3, 5, and 7 are prime. 9 = 3 × 3.",
    },
    {
        "prompt": "Which one is the odd one out? Apple, Banana, Carrot, Cherry",
        "correct": "Carrot",
        "distractors": ["Apple", "Banana", "Cherry"],
        "explanation": "A carrot is a vegetable. The others are fruits.",
    },
    {
        "prompt": "Which one is the odd one out? Square, Circle, Triangle, Cube",
        "correct": "Cube",
        "distractors": ["Square", "Circle", "Triangle"],
        "explanation": "A cube is solid (3D). The others are flat shapes.",
    },
    {
        "prompt": "Which number does not belong? 16, 25, 36, 42",
        "correct": "42",
        "distractors": ["16", "25", "36"],
        "explanation": "16, 25, and 36 are square numbers. 42 is not.",
        "hard": True,
    },
    {
        "prompt": "Which one is the odd one out? Violin, Guitar, Cello, Trumpet",
        "correct": "Trumpet",
        "distractors": ["Violin", "Guitar", "Cello"],
        "explanation": "A trumpet is a brass instrument. The others have strings.",
    },
    {
        "prompt": "Which one is the odd one out? Red, Blue, Green, Heavy",
        "correct": "Heavy",
        "distractors": ["Red", "Blue", "Green"],
        "explanation": "Heavy is not a color.",
    },
    {
        "prompt": "Which number does not belong? 11, 13, 17, 21",
        "correct": "21",
        "distractors": ["11", "13", "17"],
        "explanation": "11, 13, and 17 are prime. 21 = 3 × 7.",
        "hard": True,
    },
    {
        "prompt": "Which one is the odd one out? Dog, Cat, Rabbit, Wolf",
        "correct": "Wolf",
        "distractors": ["Dog", "Cat", "Rabbit"],
        "explanation": "A wolf is wild. The others are common pets.",
    },
    {
        "prompt": "Which month does not belong? January, March, June, July",
        "correct": "June",
        "distractors": ["January", "March", "July"],
        "explanation": "June has 30 days. The others have 31.",
        "hard": True,
    },
    {
        "prompt": "Which number does not belong? 64, 81, 100, 110",
        "correct": "110",
        "distractors": ["64", "81", "100"],
        "explanation": "64, 81, and 100 are square numbers. 110 is not.",
        "hard": True,
    },
    {
        "prompt": "Which number does not belong? 8, 27, 64, 100",
        "correct": "100",
        "distractors": ["8", "27", "64"],
        "explanation": "8 = 2³, 27 = 3³, 64 = 4³. 100 is not a cube number.",
        "hard": True,
    },
    {
        "prompt": "Which number does not belong? 121, 144, 169, 150",
        "correct": "150",
        "distractors": ["121", "144", "169"],
        "explanation": "121 = 11², 144 = 12², 169 = 13². 150 is not a square number.",
        "hard": True,
    },
    {
        "prompt": "Which one is the odd one out? Mercury, Venus, Earth, Titan",
        "correct": "Titan",
        "distractors": ["Mercury", "Venus", "Earth"],
        "explanation": "Titan is a moon of Saturn. The others are planets.",
        "hard": True,
    },
]

SPATIAL_ITEMS: List[dict] = [
    {
        "prompt": "How many squares are shaded?",
        "correct": "5",
        "distractors": ["4", "6", "7"],
        "explanation": "Count the blue squares: 5 are shaded.",
        "image": _grid_figure(3, 3, [(0, 0), (0, 1), (1, 2), (2, 0), (2, 2)]),
    },
    {
        "prompt": "The arrow turns 90° clockwise in each frame. Which arrow comes next?",
        "correct": "← Left",
        "distractors": ["↑ Up", "→ Right", "↓ Down"],
        "explanation": "Up, right, down... the next quarter turn points left.",
        "image": _arrow_figure(),
    },
    {
        "prompt": "How many triangles are in this figure?",
        "correct": "3",
        "distractors": ["1", "2", "4"],
        "explanation": "There are 2 small triangles plus the 1 big outer triangle.",
        "image": _triangle_figure(),
    },
    {
        "prompt": "A square is cut in half by one straight line through its middle. Which two shapes do you get?",
        "correct": "Two rectangles",
        "distractors": ["Two triangles", "Two circles", "A triangle and a square"],
        "explanation": "A straight cut through the middle of a square makes two rectangles.",
    },
    {
        "prompt": "Which shape has exactly 3 corners?",
        "correct": "Triangle",
        "distractors": ["Square", "Circle", "Pentagon"],
        "explanation": "A triangle has 3 sides and 3 corners.",
    },
    {
        "prompt": "Which letter looks exactly the same in a mirror?",
        "correct": "H",
        "distractors": ["b", "d", "P"],
        "explanation": "H has left-right symmetry. b and d swap in a mirror, and P flips.",
    },
    {
        "prompt": "A square sheet is folded in half twice. One hole is punched through all layers. How many holes are in the sheet when it is unfolded?",
        "correct": "4",
        "distractors": ["1", "2", "8"],
        "explanation": "Two folds make 4 layers, so one punch makes 4 holes.",
        "hard": True,
    },
    {
        "prompt": "A 3×3×3 cube is painted on the outside, then cut into 27 small cubes. How many small cubes have exactly 3 painted faces?",
        "correct": "8",
        "distractors": ["4", "6", "12"],
        "explanation": "Only the 8 corner cubes have 3 painted faces.",
        "hard": True,
    },
    {
        "prompt": "This arrow points right. Which way does it point after a half turn (180°)?",
        "correct": "Left",
        "distractors": ["Up", "Right", "Down"],
        "explanation": "A half turn points the arrow the opposite way.",
        "image": _single_arrow_figure(),
    },
    {
        "prompt": "How many small squares are still empty?",
        "correct": "10",
        "distractors": ["6", "8", "12"],
        "explanation": "A 4×4 grid has 16 squares. 16 − 6 shaded = 10 empty.",
        "image": _grid_figure(
            4, 4, [(0, 0), (0, 1), (0, 2), (1, 0), (2, 1), (3, 3)], cell=30
        ),
    },
    {
        "prompt": "Every square on the border is shaded. How many squares stay unshaded?",
        "correct": "1",
        "distractors": ["0", "3", "4"],
        "explanation": "Only the center square is not on the border of a 3×3 grid.",
        "image": _grid_figure(
            3,
            3,
            [(r, c) for r in range(3) for c in range(3) if (r, c) != (1, 1)],
        ),
        "hard": True,
    },
    {
        "prompt": "All border squares are shaded. How many squares stay unshaded?",
        "correct": "4",
        "distractors": ["2", "6", "8"],
        "explanation": "A 4×4 grid has 16 squares. 12 are on the border, so 16 − 12 = 4.",
        "image": _grid_figure(
            4,
            4,
            [
                (r, c)
                for r in range(4)
                for c in range(4)
                if r in (0, 3) or c in (0, 3)
            ],
            cell=30,
        ),
        "hard": True,
    },
    {
        "prompt": "A cube is painted on all faces, then cut into 64 equal small cubes. How many small cubes have exactly 2 painted faces?",
        "correct": "24",
        "distractors": ["16", "32", "8"],
        "explanation": "There are 12 edges. Each edge has 2 middle cubes: 12 × 2 = 24.",
        "hard": True,
    },
    {
        "prompt": "How many squares of all sizes are in a 4×4 grid?",
        "correct": "30",
        "distractors": ["16", "20", "25"],
        "explanation": "16 of size 1×1, 9 of size 2×2, 4 of size 3×3, and 1 of size 4×4: 16 + 9 + 4 + 1 = 30.",
        "hard": True,
    },
    {
        "prompt": "The minute hand of a clock moves how many degrees in 20 minutes?",
        "correct": "120°",
        "distractors": ["60°", "90°", "150°"],
        "explanation": "20 minutes is one third of an hour. 360 ÷ 3 = 120.",
        "hard": True,
    },
]


def _prep_items(rng: random.Random, items: Sequence[dict]) -> List[dict]:
    out: List[dict] = []
    for item in items:
        options, answer = _build_options(rng, item["correct"], item["distractors"])
        out.append(
            {
                "prompt": item["prompt"],
                "options": options,
                "answer": answer,
                "explanation": item.get("explanation", ""),
                "image": item.get("image"),
                "hard": bool(item.get("hard", False)),
            }
        )
    return out


# ----------------------------------------------------------------------- public
def public_question(question: Optional[dict]) -> Optional[dict]:
    """Question data safe to send to the overlay during a live round."""
    if not question:
        return None
    category = question.get("category", "math")
    info = CATEGORIES.get(category, {"label": str(category).upper(), "emoji": "🧠", "color": "#60a5fa"})
    return {
        "id": question.get("id", ""),
        "category": category,
        "category_label": question.get("category_label", info["label"]),
        "category_emoji": question.get("category_emoji", info["emoji"]),
        "category_color": question.get("category_color", info["color"]),
        "prompt": question["prompt"],
        "text": question["prompt"],
        "options": list(question["options"]),
        "image": question.get("image"),
        "option_images": list(question["option_images"])
        if question.get("option_images")
        else None,
        "boss": bool(question.get("boss")),
        "hard": bool(question.get("hard")),
    }


class QuizBank:
    """Mixes template questions with a curated set. Avoids recent repeats."""

    def __init__(self, rng: Optional[random.Random] = None):
        self.rng = rng or random.Random()
        self._logic = _prep_items(self.rng, LOGIC_ITEMS)
        self._odd = _prep_items(self.rng, ODD_ITEMS)
        self._spatial = _prep_items(self.rng, SPATIAL_ITEMS)
        self._bag: List[str] = []
        self._last_category: Optional[str] = None
        self._recent: Deque[str] = deque(maxlen=30)
        self._seq = 0

    def _next_category(self) -> str:
        # Every bag holds each category once, so all five types stay balanced.
        if not self._bag:
            pool = list(CATEGORIES)
            self.rng.shuffle(pool)
            # We pop from the end; never start a new bag with the last category.
            if pool[-1] == self._last_category and len(pool) > 1:
                pool[0], pool[-1] = pool[-1], pool[0]
            self._bag = pool
        cat = self._bag.pop()
        self._last_category = cat
        return cat

    def _pick(self, category: str, boss: bool) -> dict:
        if category == "math":
            pool = MATH_HARD if boss else MATH_EASY
            return dict(self.rng.choice(pool)(self.rng))
        if category == "sequence":
            pool = SEQ_HARD if boss else SEQ_EASY
            return dict(self.rng.choice(pool)(self.rng))
        if category == "matrix":
            return _gen_raven_matrix(self.rng)
        curated = {
            "logic": self._logic,
            "odd": self._odd,
            "spatial": self._spatial,
        }[category]
        hard_pool = [item for item in curated if item["hard"]]
        if boss and hard_pool:
            pool = hard_pool
        elif hard_pool and self.rng.random() < 0.75:
            # Most regular rounds use the harder items; easier ones add variety.
            pool = hard_pool
        else:
            pool = curated
        return dict(self.rng.choice(pool))

    @staticmethod
    def _signature(question: dict) -> str:
        images = question.get("option_images") or []
        return "\x1f".join(
            [
                str(question.get("prompt", "")),
                str(question.get("image") or ""),
                *sorted(str(img) for img in images),
            ]
        )

    def next_question(
        self, boss: bool = False, category: Optional[str] = None
    ) -> dict:
        cat = category if category in CATEGORIES else self._next_category()
        question: dict = {}
        sig = ""
        for _ in range(200):
            question = self._pick(cat, boss)
            sig = self._signature(question)
            if sig not in self._recent:
                break
        self._seq += 1
        info = CATEGORIES[cat]
        question["id"] = f"{cat}-{self._seq}"
        question["category"] = cat
        question["category_label"] = info["label"]
        question["category_emoji"] = info["emoji"]
        question["category_color"] = info["color"]
        question["boss"] = bool(boss)
        question["hard"] = bool(question.get("hard", boss))
        question.setdefault("image", None)
        question.setdefault("option_images", None)
        question.setdefault("explanation", "")
        self._recent.append(self._signature(question))
        return question
