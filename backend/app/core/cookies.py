import hashlib


def hash_of(token: str) -> str:
    # The database only holds hashes, so a copy of it contains no usable session.
    return hashlib.sha256(token.encode()).hexdigest()
