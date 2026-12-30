"""python test_pismo.py: messy pages must stay inside the area the pen holder can reach."""
import random
import pismo

box = [[{"x": 0, "y": 0}, {"x": 4, "y": 0}, {"x": 4, "y": 7}, {"x": 0, "y": 7}, {"x": 0, "y": 0}]]
hook = [[{"x": 3, "y": -2}, {"x": 1, "y": -1}]]
font = pismo.align({"H": [{"strokes": box}] * 3, "Á": [{"strokes": box + hook}] * 3})
for pismo.MESSY in (0, 1.5, 3):
    for seed in range(200):
        random.seed(seed)
        pismo.gcode(pismo.layout("\n".join(["ÁHHÁ " * 12] * 2), font))  # gcode() asserts the safe area
pismo.MESSY = 0
pismo.layout("l", pismo.align({"l": [{"strokes": [[{"x": 0, "y": 0}, {"x": 0, "y": 7}]]}]}))  # no width, must not divide by zero
last = (0, 0)
for _, now in zip(range(5000), pismo.crooked()):
    assert min(now) >= 0, "a line runs uphill"
    assert all(abs(a - b) <= 2.001 for a, b in zip(now, last)), "uneven line gap"
    last = now
arc = [(0, 0), (3, 1), (5, 4), (5, 8), (0, 8)]
curve = pismo.smooth(arc)
assert all(min(abs(complex(*p) - complex(*q)) for q in curve) < 1e-6 for p in arc), "smoothing must keep the drawn points"
assert max(p[0] for p in curve) < 5.6 and max(p[1] for p in curve) < 8.01, "smoothing must not swing out"
i = [[{"x": 0, "y": 5}, {"x": 0, "y": 7}], [{"x": 0, "y": 2}, {"x": 3, "y": -1}]]
assert pismo.body("í", i) == (5, 7), "a long accent is not the letter"
a = [[{"x": x, "y": y} for x, y in ((3, 4), (1, 4), (0, 6), (.5, 7), (3, 4), (3, 6.9), (4, 7), (9, 6.5))]]
short, lean = pismo.stem_a(a)
assert lean == 0 and short[0][-1]["x"] == 4, "the leg of an a is upright and its long tail goes"
assert pismo.upright("a", [a[0][:4] + [{"x": 9, "y": 5}]]) is None, "an a without a leg is left out"
assert pismo.tired(0) == 0 and pismo.tired(1e9) == pismo.TIRED > pismo.tired(100) > 0, "the hand gets tired down the page"
print("OK")
