"""Changing a password in Settings must not count as confirming the email address."""
import unittest

from app import auth, db
from tests.test_app import Base


class PasswordChangeDoesNotConfirmEmail(Base):
    def test_unconfirmed_stays_unconfirmed(self):
        with self.app.test_request_context():
            uid = db.execute("INSERT INTO users(email, password_hash, created_at) VALUES (?,?,?)",
                             ("unconfirmed@example.com", "x", db.now()))
            auth.change_password(db.query("SELECT * FROM users WHERE id=?", (uid,), one=True), "another-password-1")
            u = db.query("SELECT * FROM users WHERE id=?", (uid,), one=True)
            self.assertIsNone(u["email_verified_at"])
            self.assertNotEqual(u["password_hash"], "x")
