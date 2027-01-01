"""`meadas_native` is written in Rust, see backend/native/README.md.

It reads and writes BLF and ASC files, and finds invalid values. None: it is not installed. Then
Python does the same, but an import takes about 7 times as long.
"""

try:
    import meadas_native
except ImportError:
    meadas_native = None
