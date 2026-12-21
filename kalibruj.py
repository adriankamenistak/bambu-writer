"""Sam zjisti vysku pera: kresli male skvrny cim dal niz a kamerou hleda prvni inkoust.
Pouziti: python kalibruj.py          (stuj u tiskarny, Ctrl+C zvedne pero)
         python kalibruj.py pohled   (jen dve fotky bez dotyku papiru, spust jako prvni)
         python kalibruj.py test     (kontrola rozpoznavani bez tiskarny)
Vysledek ulozi do kalibrace.json, pismo.py si ho nacte samo."""
import io, json, math, re, socket, ssl, struct, sys, time
from pathlib import Path
from PIL import Image, ImageChops, ImageFilter
from pismo import OX, OY, SAFE_X, SAFE_Y, HERE, OUT

START, FLOOR = 30, 5            # look height (reset from the measured gap) and the lowest height ever allowed
PRESS = 0.7                     # drawing height below first ink (14 -> 13.3 was confirmed good)
SPOTS = [(85, 212), (105, 212)] # pen position on the bed for the coarse and the fine pass
PARK = (230, 250)               # nozzle position while the camera looks
CELL, DARKER = 16, 6            # detection grid in px, minimum darkening of a cell (0-255)


def log(msg):
    print(msg, flush=True)
    with open(OUT / "kalibrace.log", "a", encoding="utf-8") as f:
        f.write(time.strftime("%H:%M:%S ") + msg + "\n")


class Failed(Exception):
    pass


# --- printer ---------------------------------------------------------------
def connect(port):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE  # the printer has a self-signed certificate
    return ctx.wrap_socket(socket.create_connection((CONF["ip"], port), 10))


def read(s, n):
    data = b""
    while len(data) < n:
        part = s.recv(n - len(data))
        if not part:
            raise Failed("Tiskarna zavrela spojeni.")
        data += part
    return data


def text(x):
    return struct.pack(">H", len(x.encode())) + x.encode()


def packet(kind, body):
    n, size = len(body), b""
    while True:
        n, d = n >> 7, n & 127
        size += bytes([d | (128 if n else 0)])
        if not n:
            return bytes([kind]) + size + body


def ask(request, done):
    """Send one request over MQTT and return the first report for which done(report) is true."""
    with connect(8883) as s:
        # the printer only allows its own topic, and its serial number is the certificate name
        serial = re.findall(rb"\x55\x04\x03[\x0c\x13].([0-9A-Z]{15})", s.getpeercert(True), re.S)
        if not serial:
            raise Failed("Nepoznal jsem seriove cislo tiskarny.")
        topic = f"device/{serial[-1].decode()}/"
        s.sendall(packet(0x10, text("MQTT") + b"\x04\xc2\x00\x3c" + text("kalibruj") + text("bblp") + text(CONF["code"])))
        if read(s, 4)[3]:
            raise Failed("Tiskarna odmitla Access Code.")
        s.sendall(packet(0x82, b"\0\1" + text(topic + "report") + b"\0"))
        s.sendall(packet(0x30, text(topic + "request") + json.dumps(request).encode()))
        end = time.time() + 15
        while time.time() < end:
            kind, n, shift = read(s, 1)[0], 0, 0
            while True:
                d = read(s, 1)[0]
                n, shift = n | (d & 127) << shift, shift + 7
                if d < 128:
                    break
            body = read(s, n)
            if kind >> 4 == 3:
                report = json.loads(body[2 + struct.unpack(">H", body[:2])[0]:]).get("print", {})
                if done(report):
                    return report
    raise Failed("Tiskarna neodpovedela.")


def status():
    return ask({"pushing": {"sequence_id": "0", "command": "pushall"}}, lambda r: "home_flag" in r and "gcode_state" in r)


def homed():
    return status()["home_flag"] & 7 == 7


def send(*lines):
    number = str(time.time_ns() % 10**9)
    r = ask({"print": {"sequence_id": number, "command": "gcode_line", "param": "\n".join(lines) + "\n"}},
            lambda r: r.get("command") == "gcode_line" and r.get("sequence_id") == number)
    if str(r.get("result", "")).lower() != "success":
        raise Failed(f"Tiskarna prikaz nepustila ({r.get('reason') or r.get('result')}). Zapni na displeji LAN Only a Developer Mode.")


def frame():
    """Average of three camera pictures in grey, to lower the noise."""
    with connect(6000) as s:
        s.sendall(struct.pack("<IIII", 0x40, 0x3000, 0, 0) + b"bblp".ljust(32, b"\0") + CONF["code"].encode().ljust(32, b"\0"))
        pics = [Image.open(io.BytesIO(read(s, struct.unpack("<I", read(s, 16)[:4])[0]))).convert("L") for _ in range(4)]
    a = Image.blend(pics[1], pics[2], 1 / 2)  # the first picture can be an old one
    return Image.blend(a, pics[3], 1 / 3)


# --- seeing ink ------------------------------------------------------------
def cells(a, b, fit=True):
    """How much darker b is than a, per grid cell, after removing the change of the whole picture."""
    def blocks(p):
        return p.filter(ImageFilter.GaussianBlur(2)).resize((p.width // CELL, p.height // CELL), Image.Resampling.BOX).tobytes()
    pa, pb = blocks(a), blocks(b)
    # the camera changes its exposure on its own: fit b = gain * a + offset on the quartiles
    qa, qb = sorted(pa), sorted(pb)
    lo, hi = len(qa) // 4, len(qa) * 3 // 4
    gain = (qb[hi] - qb[lo]) / (qa[hi] - qa[lo]) if fit and qa[hi] > qa[lo] else 1
    offset = qb[lo] - gain * qa[lo] if fit else 0
    return [max(0, round(x * gain + offset - y)) for x, y in zip(pa, pb)]


def changed(a, b, fit=True):
    """Grid cells (column, row) that differ between two pictures."""
    cols = a.width // CELL
    return [(i % cols, i // cols) for i, v in enumerate(cells(a, b, fit)) if v >= DARKER] + \
           [(i % cols, i // cols) for i, v in enumerate(cells(b, a, fit)) if v >= DARKER]


def tip_box(hover, parked):
    """Pixel box around the pen tip: the lowest cell of the biggest change (head with pen) when the pen hovers over the spot."""
    left, groups = set(changed(hover, parked, fit=False)), []  # the moved head is no exposure change
    while left:
        group, todo = set(), [left.pop()]
        while todo:
            c = todo.pop()
            group.add(c)
            near = {(c[0] + dx, c[1] + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)} & left
            left -= near
            todo += near
        groups.append(group)
    if not groups:
        raise Failed("Kamera nenasla hrot pera. Posli Claudovi kalibrace.jpg.")
    col, row = max(max(groups, key=len), key=lambda c: c[1])
    x, y = col * CELL, row * CELL
    return (max(0, x - 160), max(0, y - 48), min(hover.width, x + 176), min(hover.height, y + 160))


def ink(before, after, box=None):
    """True for one small new dark spot, False for nothing, None when the whole scene changed."""
    if box:  # only the paper around the tip counts, so a person moving outside it does not matter
        before, after = before.crop(box), after.crop(box)
    dark = [i for i, v in enumerate(cells(before, after)) if v >= DARKER]
    light = [v for v in cells(after, before) if v >= DARKER]
    if len(dark) + len(light) > 40:
        return None
    cols = before.width // CELL
    near = [i for i in dark if any(j != i and abs(i % cols - j % cols) <= 1 and abs(i // cols - j // cols) <= 1 for j in dark)]
    return len(near) >= 2


# --- calibration -----------------------------------------------------------
def patch(spot, z):
    """Lower the pen, hatch 8 x 4 mm, lift, park. Returns the G-code and its duration in seconds."""
    x, y = spot[0] - OX, spot[1] - OY
    assert SAFE_X[0] <= x - 4 and x + 4 <= SAFE_X[1] and SAFE_Y[0] <= y and y + 4 <= SAFE_Y[1], "mimo bezpecnou oblast"
    assert FLOOR <= z <= START
    out = ["G90", "G21", f"G1 Z{START} F600", f"G0 X{x - 4} Y{y} F6000", f"G1 Z{z:.2f} F600", "G4 P30"]
    for i in range(11):
        out += [f"G1 Y{y + i * .4:.2f} F1200", f"G1 X{x + (4 if i % 2 == 0 else -4)} F1200"]
    out += [f"G1 Z{START} F600", f"G0 X{PARK[0]} Y{PARK[1]} F6000", "M400"]
    travel = 2 * math.dist((x, y), PARK) / 100
    return out, travel + 2 * (START - z) / 10 + 92 / 20 + 1


def settle(box=None):
    """Wait until two pictures in a row match, so the printer has stopped moving."""
    last = frame()
    for _ in range(15):
        now = frame()
        a, b = (last.crop(box), now.crop(box)) if box else (last, now)
        if len(changed(a, b)) <= 2:
            return now
        last = now
    raise Failed("Kamera nevidi stabilni obraz. Zavri dvirka, nehybej se pred tiskarnou a zkus to znovu.")


def look(before, box):
    """Wait until the head is parked again, then answer whether new ink is on the paper."""
    after = settle(box)
    after.save(OUT / "kalibrace.jpg")
    b, c = before.crop(box), after.crop(box)
    log(f"  kamera: tmavsi {sum(v >= DARKER for v in cells(b, c))}, svetlejsi {sum(v >= DARKER for v in cells(c, b))}")
    seen = ink(before, after, box)
    if seen is None:
        raise Failed("Obraz kolem hrotu se cely zmenil (svetlo, papir?). Posli Claudovi kalibrace.jpg.")
    return seen, after


def search(spot, heights, ask_below):
    box = find_tip(spot)
    # ask_below: under this height a human confirms every step, in case the camera misses the ink
    before = settle(box)
    for z in heights:
        if z < ask_below and input(f"Z {z:.1f}: je mezi hrotem a papirem porad mezera a papir cisty? (ano/ne) ").strip().lower() != "ano":
            raise Failed("Zastaveno. Pero pise, ale kamera ho nevidi; posli Claudovi kalibrace.jpg.")
        lines, seconds = patch(spot, z)
        log(f"Z {z:.1f}: kreslim, odstup od tiskarny")
        send(*lines)
        time.sleep(seconds)
        seen, after = look(before, box)
        after.save(OUT / "kalibrace.jpg")
        log(f"Z {z:.1f}: {'INKOUST' if seen else 'nic'}")
        if seen:
            return z
        before = after
    return None


def find_tip(spot):
    send("G90", "G21", f"G1 Z{START} F600", f"G0 X{spot[0] - OX} Y{spot[1] - OY} F6000", "M400")
    time.sleep(4)  # so the move has surely started
    hover = settle()
    send("G90", f"G0 X{PARK[0]} Y{PARK[1]} F6000", "M400")
    time.sleep(4)  # so the move has surely started
    box = tip_box(hover, settle())
    log(f"Hrot v obraze kolem {box}")
    return box


def prepare():
    s = status()
    if s["gcode_state"] not in ("IDLE", "FINISH", "FAILED"):
        raise Failed("Tiskarna prave pracuje.")
    if not any(l.get("mode") == "on" for l in s.get("lights_report", [])):
        raise Failed("Zapni svetlo v tiskarne, kamera by nic nevidela.")
    if not homed():
        print("Tiskarna nezna svou polohu. SUNDEJ drzak s perem i papir, jinak pero narazi.")
        if input("Az bude drzak dole, napis SUNDANO: ").strip() != "SUNDANO":
            raise Failed("Zruseno, nic se nepohnulo.")
        send("G90", "G21", "G28", "G1 Z100 F600", "G0 X128 Y128 F6000", "M400")
        end = time.time() + 180
        while not homed():
            if time.time() > end:
                raise Failed("Homing se nedokoncil.")
            time.sleep(3)
        input("Pockej, az se tiskarna uplne zastavi. Pak poloz papir, nasad drzak s perem a dej Enter. ")
    else:
        send("G90", "G21", "G1 Z100 F600")
    if not homed():
        raise Failed("Tiskarna mezitim ztratila polohu, spust to znovu.")
    global START
    answer = input("Podlozka je dole (Z 100). Kolik mm je mezi hrotem pera a papirem? Zmer pravitkem: ")
    try:
        gap = float(answer.replace(",", ".").replace("mm", ""))
    except ValueError:
        raise Failed("Tomu cislu nerozumim, spust to znovu a napis treba 60.")
    if not 5 <= gap <= 95:
        raise Failed("Mezera musi byt mezi 5 a 95 mm.")
    START = min(95, round(100 - gap + 10))
    log(f"Mezera {gap} mm, start Z {START}")  # 10 mm above the expected contact covers a rough measurement


def view():
    """Hover over the first spot, then park, and save what the camera sees. Never touches the paper."""
    x, y = SPOTS[0][0] - OX, SPOTS[0][1] - OY
    for name, (px, py) in (("pohled-misto", (x, y)), ("pohled-stranou", PARK)):
        send("G90", "G21", f"G1 Z{START} F600", f"G0 X{px} Y{py} F6000", "M400")
        time.sleep(12)
        frame().save(OUT / f"{name}.jpg")
    send("G90", "G1 Z100 F600")
    print("Hotovo, fotky pohled-misto.jpg a pohled-stranou.jpg jsou ve Stazenych.")


def calibrate():
    old = HERE / "kalibrace.json"
    # no earlier run: confirm every step; otherwise only 1 mm below the last known contact
    ask_below = json.loads(old.read_text())["z"] + PRESS - 1 if old.exists() else 99
    send("G90", "G21", f"G1 Z{START} F600", f"G0 X{PARK[0]} Y{PARK[1]} F6000", "M400")
    time.sleep(11)
    rough = search(SPOTS[0], [START - 5 - i * .5 for i in range(int((START - 5 - FLOOR) * 2) + 1)], ask_below)
    if rough is None:
        raise Failed("Pero nikde nepsalo. Zkontroluj vicko a inkoust.")
    if rough == START - 5:
        raise Failed("Pero psalo hned napoprve, je moc nizko. Zasun ho vys a spust to znovu.")
    first = search(SPOTS[1], [max(FLOOR, rough + .4 - i * .1) for i in range(6)], 0)
    if first is None:
        raise Failed("Jemne mereni nesedi s hrubym. Spust to znovu.")
    z = round(first - PRESS, 2)
    (HERE / "kalibrace.json").write_text(json.dumps({"z": z}))
    send("G90", "G1 Z100 F600")
    log(f"Hotovo: prvni inkoust Z {first:.1f}, kresli se na Z {z}. pismo.py to uz pouziva. Vymen papir.")


def test():
    from PIL import ImageDraw
    import random
    rnd = random.Random(1)
    paper = Image.new("L", (1280, 720), 60)
    ImageDraw.Draw(paper).polygon([(60, 690), (475, 520), (1225, 650), (1225, 720), (60, 720)], fill=190)
    def grain(p):
        return ImageChops.add(p, Image.frombytes("L", p.size, rnd.randbytes(p.width * p.height)).point(lambda v: v // 40))
    spot = paper.copy()
    d = ImageDraw.Draw(spot)
    for i in range(6):
        d.line([(600, 600 + i * 4), (650, 602 + i * 4)], fill=110)
    head = paper.copy()
    ImageDraw.Draw(head).rectangle((600, 0, 900, 600), fill=220)
    assert ink(grain(paper), grain(paper)) is False
    assert ink(grain(paper), grain(paper.point(lambda v: v + 3))) is False
    on_paper = (450, 580, 800, 720)  # exposure is evened out inside the box around the tip, which is all paper
    assert ink(grain(paper), grain(paper.point(lambda v: v * .85)), on_paper) is False
    assert ink(grain(paper), grain(spot.point(lambda v: v * .85)), on_paper) is True
    assert ink(grain(paper), grain(spot)) is True
    assert ink(grain(paper), grain(head)) is not True  # exposure fit may absorb it; settle() has waited for the head anyway
    for s in SPOTS:
        for z in (FLOOR, START - 5):
            lines, seconds = patch(s, z)
            assert not any(l.startswith("G28") for l in lines) and 5 < seconds < 30
            assert lines[-3] == f"G1 Z{START} F600"
    assert packet(0x30, b"x" * 200)[:3] == b"\x30\xc8\x01"
    hover, parked = Image.open(OUT / "pohled-misto.jpg").convert("L"), Image.open(OUT / "pohled-stranou.jpg").convert("L")
    box = tip_box(hover, parked)
    assert box[0] < 245 < box[2] and box[1] < 438 < box[3], box
    shadow = parked.copy()
    ImageDraw.Draw(shadow).rectangle((600, 450, 1200, 720), fill=40)
    assert ink(parked, shadow) is None and ink(parked, shadow, box) is False
    spotted = parked.copy()
    for i in range(5):
        ImageDraw.Draw(spotted).line([(225, 460 + i * 3), (270, 462 + i * 3)], fill=90, width=2)
    assert ink(parked, spotted, box) is True
    print("Test OK")


if __name__ == "__main__":
    if sys.argv[1:] == ["test"]:
        test()
        sys.exit()
    if sys.argv[1:] not in ([], ["pohled"]):
        sys.exit(__doc__)
    if not (HERE / "tiskarna.json").exists():
        sys.exit("Chybi tiskarna.json, spust nejdriv posli.py.")
    CONF = json.loads((HERE / "tiskarna.json").read_text())
    try:
        prepare()
        view() if sys.argv[1:] else calibrate()
    except (Failed, OSError, KeyboardInterrupt) as e:
        log(f"\n{type(e).__name__}: {e or 'Preruseno.'}")
        try:
            if homed():
                send("G90", "G1 Z100 F600")
                print("Pero je zvednute.")
        except (Failed, OSError):
            print("Pero se nepodarilo zvednout, zastav tiskarnu z displeje.")
        sys.exit(1)
