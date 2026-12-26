import ssl

from app.core.config import get_settings


def tls_context() -> ssl.SSLContext:
    """For requests to Microsoft. Trusts the company certificate in addition to the public ones."""
    context = ssl.create_default_context()
    path = get_settings().ca_file
    try:
        data = path.read_bytes() if path else b""
        if data:
            # Windows exports certificates as text (PEM, "Base-64") or binary (DER).
            pem = b"-----BEGIN" in data
            context.load_verify_locations(cadata=data.decode("ascii", "ignore") if pem else data)
            # Many company certificates miss details that only the strict mode of Python asks for.
            # Signatures, dates and host names are still checked.
            context.verify_flags &= ~ssl.VERIFY_X509_STRICT
    except (OSError, ValueError) as exc:  # ssl.SSLError is an OSError
        raise RuntimeError(
            f"The company certificate {path} cannot be used: {exc}. "
            "See “Company proxy” in README.md."
        ) from exc
    return context
