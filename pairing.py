"""Сполучення з апкою: шестизначний код із лаунчера перетворюється на спільний ключ.

Код мережею не передається. Обидві сторони роблять обмін Діффі-Геллмана з основою, виведеною з коду
(відома схема SPEKE), тому підслухана розмова не дає перебрати код, а хто не знає його, має одну спробу
на кожен запуск. Далі кожна команда апки підписана цим ключем і одноразовим числом.
"""
import hashlib
import hmac
import json
import secrets
import threading
import time

from profiles import DATA_DIR, write_json
from texts import msg

CODE_FILE, PHONES_FILE = DATA_DIR / "pairing.json", DATA_DIR / "phones.json"
LIFETIME, ATTEMPTS, NONCE_LIFETIME = 120, 5, 30
# Група 14 з RFC 3526
PRIME = int(
    "FFFFFFFFFFFFFFFFC90FDAA22168C234C4C6628B80DC1CD129024E088A67CC74"
    "020BBEA63B139B22514A08798E3404DDEF9519B3CD3A431B302B0A6DF25F1437"
    "4FE1356D6D51C245E485B576625E7EC6F44C42E9A637ED6B0BFF5CB6F406B7ED"
    "EE386BFB5A899FA5AE9F24117C4B1FE649286651ECE45B3DC2007CB8A163BF05"
    "98DA48361C55D39A69163FA8FD24CF5F83655D23DCA3AD961C62F356208552BB"
    "9ED529077096966D670C354E4ABC9804F1746C08CA18217C32905E462E36CE3B"
    "E39E772C180E86039B2783A2EC07A28FB5C55DF06F4C52C9DE2BCBF695581718"
    "3995497CEA956AE515D2261898FA051015728E5A8AACAA68FFFFFFFFFFFFFFFF", 16)


class PairingError(Exception):
    pass


def _read(path):
    try:
        data = json.loads(path.read_text("utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def new_code():
    """Викликає лаунчер: новий код, дійсний дві хвилини."""
    code = "%06d" % secrets.randbelow(1000000)
    write_json(CODE_FILE, {"code": code, "until": time.time() + LIFETIME, "tries": 0}, 0o600)
    return code


def drop_code():
    CODE_FILE.unlink(missing_ok=True)


def code_waits():
    return bool(_read(CODE_FILE))


def phones():
    return {k: v for k, v in _read(PHONES_FILE).items() if isinstance(v, dict) and isinstance(v.get("key"), str)}


def forget_phones():
    PHONES_FILE.unlink(missing_ok=True)


def base(code):
    raw = b"".join(hashlib.sha256(b"stalker-pda %d " % i + code.encode()).digest() for i in range(8))
    return pow(int.from_bytes(raw, "big") % PRIME, 2, PRIME)


def public(code, secret):
    return pow(base(code), secret, PRIME)


def shared_key(other, secret, a, b):
    """Ключ залежить від обох відкритих чисел, тому підмінити одне з них непомітно не можна."""
    common = pow(other, secret, PRIME).to_bytes(256, "big")
    return hashlib.sha256(common + a.to_bytes(256, "big") + b.to_bytes(256, "big")).digest()


def mac(key, *parts):
    return hmac.new(key, "\n".join(parts).encode("utf-8"), hashlib.sha256).hexdigest()


class Pairing:
    """Частина, що живе в службі."""

    def __init__(self):
        self.lock = threading.Lock()
        self.sessions, self.nonces = {}, {}

    def begin(self, a, name):
        """Апка надіслала своє число. Повертає (номер розмови, наше число)."""
        with self.lock:
            waiting = _read(CODE_FILE)
            try:
                code, until, tries = str(waiting["code"]), float(waiting["until"]), int(waiting["tries"])
            except (KeyError, TypeError, ValueError):
                raise PairingError(msg("pc.pair_press")) from None
            if time.time() > until or tries >= ATTEMPTS:
                drop_code()
                raise PairingError(msg("pc.pair_old"))
            if not 1 < a < PRIME - 1:
                raise PairingError(msg("pc.bad_request"))
            write_json(CODE_FILE, dict(waiting, tries=tries + 1), 0o600)
            secret = secrets.randbits(512)
            b = public(code, secret)
            number = secrets.token_hex(8)
            self.sessions = {number: (shared_key(a, secret, a, b), name, code)}  # нова розмова скасовує попередню
            return number, b

    def finish(self, number, proof):
        """Апка довела, що знає код. Повертає (номер телефона, наш доказ)."""
        with self.lock:
            key, name, code = self.sessions.pop(number, (None, None, None))
            if key is None or _read(CODE_FILE).get("code") != code or not same(mac(key, "phone"), proof):
                raise PairingError(msg("pc.pair_wrong"))
            drop_code()
            phone, known = secrets.token_hex(8), phones()
            known[phone] = {"name": name, "key": mac(key, "commands"), "added": int(time.time())}
            write_json(PHONES_FILE, known, 0o600)
            return phone, mac(key, "computer")

    def nonce(self):
        with self.lock:
            now = time.monotonic()
            self.nonces = {n: t for n, t in list(self.nonces.items())[-200:] if now - t < NONCE_LIFETIME}
            number = secrets.token_hex(16)
            self.nonces[number] = now
            return number

    def check(self, phone, nonce, path, body, sign):
        """Чи справді команду надіслав сполучений телефон. Число годиться один раз."""
        with self.lock:
            made = self.nonces.pop(nonce, None)
        known = phones().get(phone)
        if known is None or made is None or time.monotonic() - made > NONCE_LIFETIME:
            return False
        return same(mac(bytes.fromhex(known["key"]), "command", nonce, path, digest(body)), sign)

    @staticmethod
    def prove(phone, nonce, body):
        """Підпис відповіді: апка бачить, що відповів саме її комп'ютер."""
        known = phones().get(phone)
        return mac(bytes.fromhex(known["key"]), "answer", nonce, digest(body)) if known and nonce else None


def same(ours, theirs):
    """Порівняння підписів за сталий час. Чуже може бути з будь-якими символами, тому порівнюємо байти."""
    return hmac.compare_digest(ours.encode("utf-8"), theirs.encode("utf-8", "surrogatepass"))


def digest(body):
    return hashlib.sha256(body).hexdigest()
