"""Question bank for the IQ MAXXING quiz branch.

Most questions come from templates, so the stream never runs out. A small
curated set covers logic, odd-one-out, and spatial items. Every question has
four options; ``answer`` is the index (0-3) of the correct option.

The IQ theme is fictional. These items are simple cognitive games, not a
validated test.
"""

from __future__ import annotations

import random
from collections import deque
from typing import Deque, Dict, Iterable, List, Optional, Sequence, Tuple

OPTION_LETTERS = ("A", "B", "C", "D")

CATEGORIES: Dict[str, Dict[str, str]] = {
    "math": {"label": "MATH", "emoji": "🧮", "color": "#60a5fa"},
    "sequence": {"label": "SEQUENCE", "emoji": "🔢", "color": "#a78bfa"},
    "logic": {"label": "LOGIC", "emoji": "🧩", "color": "#22d3ee"},
    "odd": {"label": "ODD ONE OUT", "emoji": "👁️", "color": "#f59e0b"},
    "spatial": {"label": "SPATIAL", "emoji": "📐", "color": "#34d399"},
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
    a = rng.randint(12, 89)
    b = rng.randint(11, 79)
    total = a + b
    return _mc(
        rng, f"{a} + {b} = ?", total, _num_distractors(total, rng, 7),
        f"{a} + {b} = {total}.",
    )


def _gen_sub2(rng: random.Random) -> dict:
    a = rng.randint(35, 99)
    b = rng.randint(12, a - 10)
    diff = a - b
    return _mc(
        rng, f"{a} − {b} = ?", diff, _num_distractors(diff, rng, 7),
        f"{a} − {b} = {diff}.",
    )


def _gen_mul(rng: random.Random) -> dict:
    a = rng.randint(3, 12)
    b = rng.randint(3, 12)
    prod = a * b
    return _mc(
        rng, f"{a} × {b} = ?", prod, _num_distractors(prod, rng, 6),
        f"{a} × {b} = {prod}.",
    )


def _gen_div(rng: random.Random) -> dict:
    b = rng.randint(3, 12)
    q = rng.randint(3, 12)
    a = b * q
    return _mc(
        rng, f"{a} ÷ {b} = ?", q, _num_distractors(q, rng, 5),
        f"{a} ÷ {b} = {q}.",
    )


def _gen_missing(rng: random.Random) -> dict:
    a = rng.randint(8, 45)
    x = rng.randint(7, 49)
    total = a + x
    return _mc(
        rng, f"{a} + ? = {total}", x, _num_distractors(x, rng, 7),
        f"{total} − {a} = {x}.",
    )


def _gen_percent(rng: random.Random) -> dict:
    percent = rng.choice([10, 20, 25, 50, 75])
    base = rng.choice([20, 40, 60, 80, 120, 160, 200])
    value = base * percent // 100
    return _mc(
        rng, f"What is {percent}% of {base}?", value,
        _num_distractors(value, rng, 5), f"{percent}% of {base} = {value}.",
    )


def _gen_average(rng: random.Random) -> dict:
    avg = rng.randint(8, 30)
    d1 = rng.randint(2, 9)
    d2 = rng.randint(2, 9)
    nums = [avg - d1, avg + d2, avg + d1 - d2]
    if any(n < 1 for n in nums) or len(set(nums)) < 2:
        nums = [avg - 2, avg, avg + 2]
    rng.shuffle(nums)
    total = sum(nums)
    return _mc(
        rng,
        f"What is the average of {nums[0]}, {nums[1]}, and {nums[2]}?",
        avg,
        _num_distractors(avg, rng, 5),
        f"The numbers add up to {total}. {total} ÷ 3 = {avg}.",
    )


def _gen_power(rng: random.Random) -> dict:
    a = rng.randint(4, 15)
    sq = a * a
    return _mc(
        rng, f"What is {a}² ?", sq, _num_distractors(sq, rng, 14),
        f"{a} × {a} = {sq}.",
    )


def _gen_twostep(rng: random.Random) -> dict:
    a = rng.randint(3, 9)
    b = rng.randint(3, 9)
    c = rng.randint(4, 25)
    total = a * b + c
    return _mc(
        rng, f"{a} × {b} + {c} = ?", total, _num_distractors(total, rng, 8),
        f"{a} × {b} = {a * b}. {a * b} + {c} = {total}.",
    )


# --------------------------------------------------------- sequence generators
def _gen_arith(rng: random.Random) -> dict:
    start = rng.randint(1, 15)
    step = rng.randint(2, 12)
    terms = [start + step * i for i in range(5)]
    nxt = terms[-1] + step
    return _mc(
        rng, _seq_prompt(terms), nxt, _num_distractors(nxt, rng, step + 4),
        f"Each step adds {step}.",
    )


def _gen_geo(rng: random.Random) -> dict:
    start = rng.randint(1, 5)
    ratio = rng.choice([2, 3, 4])
    terms = [start * ratio ** i for i in range(4)]
    nxt = terms[-1] * ratio
    return _mc(
        rng, _seq_prompt(terms), nxt, _num_distractors(nxt, rng, 10),
        f"Each step multiplies by {ratio}.",
    )


def _gen_alternating(rng: random.Random) -> dict:
    start = rng.randint(6, 20)
    up = rng.randint(4, 9)
    down = rng.randint(1, up - 1)
    terms = [start]
    for i in range(4):
        terms.append(terms[-1] + (up if i % 2 == 0 else -down))
    nxt = terms[-1] + up
    return _mc(
        rng, _seq_prompt(terms), nxt, _num_distractors(nxt, rng, 6),
        f"The pattern alternates: +{up}, −{down}.",
    )


def _gen_squares(rng: random.Random) -> dict:
    n = rng.randint(2, 7)
    terms = [(n + i) ** 2 for i in range(4)]
    nxt = (n + 4) ** 2
    return _mc(
        rng, _seq_prompt(terms), nxt, _num_distractors(nxt, rng, 12),
        f"These are square numbers: {n}², {n + 1}², {n + 2}², {n + 3}², {n + 4}².",
    )


def _gen_incr(rng: random.Random) -> dict:
    start = rng.randint(2, 10)
    d0 = rng.randint(2, 5)
    terms = [start]
    for step in range(d0, d0 + 4):
        terms.append(terms[-1] + step)
    nxt = terms[-1] + (d0 + 4)
    return _mc(
        rng, _seq_prompt(terms), nxt, _num_distractors(nxt, rng, 8),
        f"The steps grow: +{d0}, +{d0 + 1}, +{d0 + 2}, +{d0 + 3}, +{d0 + 4}.",
    )


def _gen_fib(rng: random.Random) -> dict:
    a = rng.randint(1, 5)
    b = rng.randint(a, 7)
    terms = [a, b]
    for _ in range(3):
        terms.append(terms[-1] + terms[-2])
    nxt = terms[-1] + terms[-2]
    return _mc(
        rng, _seq_prompt(terms), nxt, _num_distractors(nxt, rng, 9),
        "Each term is the sum of the two before it.",
    )


def _gen_double_plus(rng: random.Random) -> dict:
    x = rng.randint(2, 6)
    terms = [x]
    for _ in range(3):
        terms.append(terms[-1] * 2 + 1)
    nxt = terms[-1] * 2 + 1
    return _mc(
        rng, _seq_prompt(terms), nxt, _num_distractors(nxt, rng, 12),
        "Each term is double the one before, plus 1.",
    )


MATH_EASY = [_gen_add2, _gen_sub2, _gen_mul, _gen_div, _gen_missing]
MATH_HARD = [_gen_percent, _gen_average, _gen_power, _gen_twostep]
SEQ_EASY = [_gen_arith, _gen_geo, _gen_alternating]
SEQ_HARD = [_gen_squares, _gen_incr, _gen_fib, _gen_double_plus]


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
        curated = {
            "logic": self._logic,
            "odd": self._odd,
            "spatial": self._spatial,
        }[category]
        pool = [item for item in curated if item["hard"] == boss]
        if not pool:
            pool = curated
        return dict(self.rng.choice(pool))

    def next_question(
        self, boss: bool = False, category: Optional[str] = None
    ) -> dict:
        cat = category if category in CATEGORIES else self._next_category()
        question: dict = {}
        for _ in range(200):
            question = self._pick(cat, boss)
            if question["prompt"] not in self._recent:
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
        question.setdefault("explanation", "")
        self._recent.append(question["prompt"])
        return question
