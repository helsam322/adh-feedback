"""Keys and encryption for the portfolio site.

Everything is derived from one master secret (env PORTFOLIO_SECRET, base64url, 32 bytes):
  page id   = first 12 chars of base32(HMAC(secret, "pid|<Student ID>"))   -> permanent page address
  page key  = HMAC(secret, "key|<Student ID>")                             -> AES-256-GCM key, only in the link's #fragment
  store key = HMAC(secret, "store")                                        -> encrypts data/store.enc
  staff key = HMAC(secret, "staff")                                        -> encrypts the staff directory
  inbox key = HMAC(secret, "inbox")                                        -> reports uploaded to data/inbox/
Nothing that can unlock a page is ever written to the repository.
"""
import base64, hashlib, hmac, json, os, gzip

PAGES_BASE = "https://helsam322.github.io/adh-feedback/"


def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def unb64u(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def secret() -> bytes:
    s = os.environ.get("PORTFOLIO_SECRET", "").strip()
    if not s:
        raise SystemExit("PORTFOLIO_SECRET is not set (GitHub: Settings → Secrets and variables → Actions).")
    b = unb64u(s)
    if len(b) < 32:
        raise SystemExit("PORTFOLIO_SECRET must be 32 random bytes, base64url.")
    return b


def derive(label: str, sec: bytes = None) -> bytes:
    return hmac.new(sec or secret(), label.encode(), hashlib.sha256).digest()


def page_id(student_id: str, sec: bytes = None) -> str:
    return base64.b32encode(derive("pid|" + student_id, sec)).decode().lower()[:12]


def page_key(student_id: str, sec: bytes = None) -> bytes:
    return derive("key|" + student_id, sec)


def page_url(student_id: str, sec: bytes = None) -> str:
    return f"{PAGES_BASE}p/{page_id(student_id, sec)}#{b64u(page_key(student_id, sec))}"


def encrypt(key: bytes, data: bytes) -> str:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    iv = os.urandom(12)
    return b64u(iv + AESGCM(key).encrypt(iv, data, None))


def decrypt(key: bytes, token: str) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    raw = unb64u(token.strip())
    return AESGCM(key).decrypt(raw[:12], raw[12:], None)


def save_store(store: dict, path: str, sec: bytes = None):
    body = gzip.compress(json.dumps(store, ensure_ascii=False, sort_keys=True).encode(), mtime=0)
    open(path, "w").write(encrypt(derive("store", sec), body) + "\n")


def load_store(path: str, sec: bytes = None) -> dict:
    return json.loads(gzip.decompress(decrypt(derive("store", sec), open(path).read())))
