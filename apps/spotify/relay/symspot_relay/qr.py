"""QR codes for the phone's pairing screen.

The phone shows its code as a link (symspot.example.com/c/KQ7M4HXT) and as
a QR code of that link, so you can scan it with any other phone instead of
typing. Drawn here because the N8 has no QR encoder.
"""

from __future__ import annotations

import io

import segno


def png(text: str, size: int = 180) -> bytes:
    """A black-on-white PNG about `size` pixels square, quiet zone included."""
    code = segno.make_qr(text, error="m")
    modules = code.symbol_size(scale=1, border=2)[0]
    out = io.BytesIO()
    code.save(out, kind="png", scale=max(1, size // modules), border=2)
    return out.getvalue()
