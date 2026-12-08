"""Password hashing and CSRF helpers.

Passwords use the widely supported `pbkdf2_sha256$iterations$salt$hash` format,
so hashes written by earlier versions of the app still verify. Only the
standard library is used.
"""

import base64
import hashlib
import hmac
import secrets
import string

ALGORITHM = 'pbkdf2_sha256'
ITERATIONS = 1_200_000
CSRF_FORM_FIELD = 'csrf_token'

_SALT_ALPHABET = string.ascii_letters + string.digits


# ---------------------------------------------------------------------------
# Passwords
# ---------------------------------------------------------------------------

def make_password(raw_password):
    """Hash a password using PBKDF2-SHA256."""
    salt = ''.join(secrets.choice(_SALT_ALPHABET) for _ in range(22))
    digest = hashlib.pbkdf2_hmac('sha256', raw_password.encode(), salt.encode(), ITERATIONS)
    encoded = base64.b64encode(digest).decode('ascii').strip()
    return f'{ALGORITHM}${ITERATIONS}${salt}${encoded}'


def check_password(raw_password, encoded):
    """Verify a password against a stored pbkdf2_sha256 hash."""
    try:
        algorithm, iterations, salt, stored = encoded.split('$', 3)
        if algorithm != ALGORITHM:
            return False
        digest = hashlib.pbkdf2_hmac('sha256', raw_password.encode(), salt.encode(), int(iterations))
    except (AttributeError, TypeError, ValueError):
        return False
    candidate = base64.b64encode(digest).decode('ascii').strip()
    return hmac.compare_digest(candidate, stored)


# ---------------------------------------------------------------------------
# CSRF
# ---------------------------------------------------------------------------

def ensure_csrf(session):
    """Return the session's CSRF token, creating it if needed."""
    token = session.get(CSRF_FORM_FIELD)
    if not token:
        token = secrets.token_urlsafe(32)
        session[CSRF_FORM_FIELD] = token
    return token


def csrf_ok(session, submitted):
    """Constant-time check of a submitted CSRF token."""
    expected = session.get(CSRF_FORM_FIELD)
    if not expected or not submitted or not isinstance(submitted, str):
        return False
    return secrets.compare_digest(expected, submitted)
