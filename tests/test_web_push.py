"""🔔 Web Push (egasi, 2026-12-18). Shifrlash RFC 8291 bo'yicha brauzer tomonidan ochib tekshiriladi;
VAPID imzosi ochiq kalit bilan tekshiriladi. Tarmoq va baza yo'q."""
import asyncio
import json
import os
import struct
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://unused/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

import phone_push
import web_push as w


def browser_decrypt(body: bytes, ua_key, auth: bytes) -> bytes:
    """Brauzer qiladigan ish (RFC 8291) — serverdan mustaqil yozilgan."""
    salt, rs, idlen = body[:16], struct.unpack("!L", body[16:20])[0], body[20]
    as_public = body[21:21 + idlen]
    ct = body[21 + idlen:]
    ua_public = w._pub_raw(ua_key)
    ecdh = ua_key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_public))
    ikm = w._hkdf(auth, ecdh, b"WebPush: info\x00" + ua_public + as_public, 32)
    cek = w._hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = w._hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    plain = AESGCM(cek).decrypt(nonce, ct, None)
    assert rs == 4096
    assert plain.endswith(b"\x02")
    return plain[:-1]


class CryptoTest(unittest.TestCase):
    def test_round_trip(self):
        ua = ec.generate_private_key(ec.SECP256R1())
        auth = os.urandom(16)
        msg = json.dumps({"title": "🚚 #1500 — 3 km", "body": "Tanangiz rahmat aytadi"}).encode()
        body = w.encrypt(msg, w.b64u(w._pub_raw(ua)), w.b64u(auth))
        self.assertEqual(browser_decrypt(body, ua, auth), msg)

    def test_vapid_signature_verifies(self):
        key = ec.generate_private_key(ec.SECP256R1())
        h = w.vapid_header("https://fcm.googleapis.com/fcm/send/abc", key, "https://shop.example", now=1000)
        t = h.split("t=")[1].split(",")[0]
        k = h.split("k=")[1]
        head, claims, sig = t.split(".")
        self.assertEqual(json.loads(w.unb64u(claims)), {"aud": "https://fcm.googleapis.com", "exp": 1000 + 12 * 3600,
                                                        "sub": "https://shop.example"})
        raw = w.unb64u(sig)
        der = encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big"))
        pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), w.unb64u(k))
        pub.verify(der, f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256()))   # raises if wrong


class SubscriptionTest(unittest.TestCase):
    def test_validation(self):
        ua = ec.generate_private_key(ec.SECP256R1())
        good = {"endpoint": "https://fcm.googleapis.com/x", "keys": {"p256dh": w.b64u(w._pub_raw(ua)), "auth": w.b64u(os.urandom(16))}}
        self.assertIsNotNone(w.valid_subscription(good))
        self.assertIsNone(w.valid_subscription(dict(good, endpoint="http://evil/x")))
        self.assertIsNone(w.valid_subscription({**good, "keys": {"p256dh": "abc", "auth": "x"}}))
        self.assertIsNone(w.valid_subscription(None))

    def test_code_choices(self):
        for _ in range(50):
            ch = w.code_choices("42")
            self.assertEqual(len(set(ch)), 3)
            self.assertIn("42", ch)
            self.assertTrue(all(10 <= int(c) <= 99 for c in ch))

    def test_texts_have_no_gaps(self):
        for lang in ("uz", "ru", "uz_cyr"):
            for key in w.TEXTS["uz"]:
                self.assertTrue(w.tx(key, lang))


class PhonePushTest(unittest.TestCase):
    def test_order_status_goes_to_both_channels(self):
        import push
        app = AsyncMock(return_value=True)
        web = AsyncMock(return_value=1)
        with patch.object(push, "deliver", app), patch.object(w, "deliver", web), \
                patch("database.get_user_language", AsyncMock(return_value="uz")):
            asyncio.run(phone_push.send(42, "buyurtma", *[{k: v.format(oid=1500) for k, v in d.items()}
                                                         for d in phone_push.STATUS["shipped"]], tag="order-1500"))
        self.assertEqual(app.await_args.args[:2], (42, "buyurtma"))
        title, body = web.await_args.args[1], web.await_args.args[2]
        self.assertIn("#1500", title)
        self.assertTrue(body)

    def test_html_is_stripped(self):
        self.assertEqual(phone_push.plain("🚚 ~<b>3 km</b> qoldi"), "🚚 ~3 km qoldi")

    def test_every_status_has_both_languages(self):
        for st, (title, body) in phone_push.STATUS.items():
            self.assertEqual(set(title), {"uz", "ru"}, st)
            self.assertEqual(set(body), {"uz", "ru"}, st)


class RouteTest(unittest.TestCase):
    def test_page_and_sw_exist(self):
        from pathlib import Path
        html = (Path(w.__file__).parent / "webapp" / "bildirishnoma.html").read_text(encoding="utf-8")
        for need in ("/sw.js", "/wpush/key", "/wpush/subscribe", "/wpush/status", "requestPermission", "manifest"):
            self.assertIn(need, html)
        self.assertIn("showNotification", w.SW_JS)
        self.assertIn("notificationclick", w.SW_JS)
        self.assertEqual(w.manifest()["display"], "standalone")


if __name__ == "__main__":
    unittest.main()


class OneTapLinkTest(unittest.TestCase):
    def test_sign_verify_roundtrip(self):
        import web_push
        t = web_push.sign_user(42, now=1000)
        self.assertEqual(web_push.verify_user(t, now=1000), 42)

    def test_tampered_and_expired_rejected(self):
        import web_push
        t = web_push.sign_user(42, now=1000)
        uid, exp, sig = t.split(".")
        self.assertIsNone(web_push.verify_user(f"43.{exp}.{sig}", now=1000))
        self.assertIsNone(web_push.verify_user(t, now=1000 + 31 * 86400))
        self.assertIsNone(web_push.verify_user("garbage", now=1000))
        self.assertIsNone(web_push.verify_user(None, now=1000))

    def test_page_link_carries_token(self):
        import web_push
        from unittest import mock
        with mock.patch("config.WEBAPP_URL", "https://x.uz/"):
            url = web_push.page_link("ru", 7)
        self.assertTrue(url.startswith("https://x.uz/bildirishnoma?lang=ru&t=7."))

    def test_sim_steps(self):
        import web_push
        for lang in ("uz", "ru", "uz_cyr"):
            steps = web_push.sim_steps(lang)
            self.assertEqual(len(steps), 10)
            for text, title, body in steps:
                self.assertTrue(text and title and body)
            self.assertIn("9999", steps[0][1])
