"""Nahraje soubor na microSD v tiskarne pres Wi-Fi. Tisk spust z displeje.
Pouziti: python posli.py [soubor]   (bez souboru posle Stazene/text-perem.gcode)
         python posli.py --spust    (a rovnou ho spusti; papir a pero uz musi byt na miste)
         --spust se po kazdem tahu zastavi a trva asi dvakrat dele, cele stranky poustej z displeje."""
import ftplib, getpass, json, math, ssl, sys, time
from pathlib import Path

CONF = Path(__file__).with_name("tiskarna.json")


class FTPS(ftplib.FTP_TLS):
    """Bambu printers speak TLS from the first byte and want the session reused for data."""
    _s = None

    @property
    def sock(self):
        return self._s

    @sock.setter
    def sock(self, s):
        self._s = self.context.wrap_socket(s) if s and not isinstance(s, ssl.SSLSocket) else s

    def ntransfercmd(self, cmd, rest=None):
        conn, size = ftplib.FTP.ntransfercmd(self, cmd, rest)
        return self.context.wrap_socket(conn, session=self.sock.session), size


def upload(path, ip, code, port=990):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE  # the printer has a self-signed certificate
    ctx.maximum_version = ssl.TLSVersion.TLSv1_2                # session reuse needs 1.2
    ftp = FTPS(context=ctx, timeout=60)  # the printer often has weak Wi-Fi
    ftp.connect(ip, port)
    ftp.login("bblp", code, secure=False)                       # already encrypted
    ftp.prot_p()
    ftp.voidcmd("TYPE I")
    data = path.read_bytes()                                   # the screen lists /model, not the card root
    with ftp.transfercmd("STOR /model/" + path.name) as conn:
        conn.sendall(data)
        try:
            conn.settimeout(3)
            conn.unwrap()
        except OSError:
            pass                                                # printer may skip the TLS goodbye
    ftp.voidresp()
    if ftp.size("/model/" + path.name) != len(data):
        raise OSError("soubor v tiskarne ma jinou velikost")
    ftp.close()


def pieces(gcode):
    """Cut a plot into pieces that each end with the pen lifted, with a duration estimate in seconds."""
    out, lines, pos, speed, seconds = [], [], {}, 10, 0
    for line in gcode.splitlines():
        if not line or line.startswith(";"):
            continue
        word = {w[0]: float(w[1:]) for w in line.split()[1:]}
        speed = word.get("F", speed * 60) / 60
        to = {**pos, **{k: v for k, v in word.items() if k in "XYZ"}}
        seconds += math.dist([pos.get(k, to[k]) for k in to], to.values()) / speed + .02 + (word.get("P", 0) / 1000 if line.startswith("G4") else 0)
        pos = to
        lines.append(line)
        if line == "G4 P100":  # pismo.py ends every stroke with a lift and this pause
            out.append((lines, seconds))
            lines, seconds = [], 0
    return out + [(lines, seconds)]


def start(path, conf):
    """Plot right away by sending stroke after stroke: the P1S refuses to start a .gcode file over the network.
    shortcut: about 1 s extra per stroke and no pause on the screen, start whole pages from the screen."""
    import kalibruj as k
    gcode = path.read_text(encoding="utf-8")
    if any(line.startswith("G28") for line in gcode.splitlines()):
        sys.exit("Soubor obsahuje homing (G28), s perem ho nespustim.")
    k.CONF = conf
    try:
        s = k.status()
        if s["gcode_state"] not in ("IDLE", "FINISH", "FAILED"):
            sys.exit("Tiskarna prave pracuje, nespustil jsem nic.")
        if s["home_flag"] & 7 != 7:
            sys.exit("Tiskarna nezna svou polohu. Zhomuj ji bez drzaku, pak to spust znovu.")
        todo = pieces(gcode)
        for i, (lines, seconds) in enumerate(todo, 1):
            k.send(*lines)
            print(f"\rTah {i}/{len(todo)}  (Ctrl+C zastavi a zvedne pero)", end="", flush=True)
            time.sleep(seconds * 1.2)  # accelerating takes extra time, never pile up moves in the printer
        print("\nHotovo.")
    except (k.Failed, OSError, KeyboardInterrupt) as e:
        print(f"\nZastaveno: {e or 'preruseno'}")
        try:
            k.send("G90", "G1 Z100 F600")
            print("Pero je zvednute.")
        except (k.Failed, OSError):
            print("Pero se nepodarilo zvednout, zastav tiskarnu z displeje.")
        sys.exit(1)


if __name__ == "__main__":
    go = "--spust" in sys.argv
    sys.argv = [a for a in sys.argv if a != "--spust"]
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.home() / "Downloads/text-perem.gcode"
    if not path.is_file():
        sys.exit(f"Soubor neexistuje: {path}")
    if CONF.exists():
        conf = json.loads(CONF.read_text())
    else:
        conf = {"ip": input("IP adresa tiskarny: ").strip(), "code": getpass.getpass("Access Code (nezobrazi se): ").strip()}
    try:
        upload(path, **conf)
    except ftplib.error_perm as e:
        sys.exit(f"Tiskarna to odmitla ({e}). Zkontroluj Access Code a microSD, pripadne smaz {CONF.name}.")
    except (OSError, EOFError, ftplib.Error) as e:
        sys.exit(f"Nepovedlo se ({e}). Zkontroluj IP adresu a ze jsi na stejne Wi-Fi.")
    CONF.write_text(json.dumps(conf))
    print(f"Nahrano: {path.name}." + ("" if go else " Ted ho spust z displeje tiskarny."))
    if go:
        start(path, conf)
