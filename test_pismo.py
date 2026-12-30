"""python test_pismo.py: messy pages must stay inside the area the pen holder can reach."""
import random
import pismo

box = [[{"x": 0, "y": 0}, {"x": 4, "y": 0}, {"x": 4, "y": 7}, {"x": 0, "y": 7}, {"x": 0, "y": 0}]]
hook = [[{"x": 3, "y": -2}, {"x": 1, "y": -1}]]
font = pismo.align({"H": [{"strokes": box}] * 3, "Á": [{"strokes": box + hook}] * 3})
for pismo.MESSY in (0, 1.5, 3):
    for seed in range(200):
        random.seed(seed)
        pismo.gcode(pismo.layout("\n".join(["ÁHHÁ " * 12] * 5), font))  # gcode() asserts the safe area
pismo.MESSY = 0
pismo.layout("l", pismo.align({"l": [{"strokes": [[{"x": 0, "y": 0}, {"x": 0, "y": 7}]]}]}))  # no width, must not divide by zero
last = (0, 0)
for _, now in zip(range(5000), pismo.crooked()):
    assert min(now) >= 0, "a line runs uphill"
    assert all(abs(a - b) <= 2.001 for a, b in zip(now, last)), "uneven line gap"
    last = now
print("OK")
