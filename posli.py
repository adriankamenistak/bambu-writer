"""Nahraje soubor na microSD v tiskarne pres Wi-Fi. Tisk spust z displeje.
Pouziti: python posli.py [soubor]   (bez souboru posle Stazene/text-perem.gcode)"""
import ftplib, getpass, json, ssl, sys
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
    ftp = FTPS(context=ctx, timeout=15)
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


if __name__ == "__main__":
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
    print(f"Nahrano: {path.name}. Ted ho spust z displeje tiskarny.")
