"""Set or change the staff password (run locally with PORTFOLIO_SECRET set):
    PORTFOLIO_SECRET=... python tools/set_staff_password.py "new password"
Writes data/staff_wrap.json (the staff key, locked with the password). Commit it; the Action rebuilds the staff page."""
import json, os, sys
sys.path.insert(0, os.path.dirname(__file__))
import pcrypto as C
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes

pw = sys.argv[1]
if len(pw) < 12:
    raise SystemExit("Use at least 12 characters.")
salt, it = os.urandom(16), 600000
wk = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=it).derive(pw.encode())
out = {"salt": C.b64u(salt), "iter": it, "wrapped": C.encrypt(wk, C.derive("staff"))}
open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "staff_wrap.json"), "w").write(json.dumps(out) + "\n")
print("Staff password set.")
