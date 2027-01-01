# meadas_native

What is too slow in Python, written in Rust with [PyO3](https://pyo3.rs): reading and writing of BLF and ASC files, and
finding signals with invalid values.

| File | Content |
|---|---|
| `src/blf.rs` | reads BLF: unpacks the containers of the file and reads the objects in them |
| `src/asc.rs` | reads ASC: the usual lines of CAN and CAN FD |
| `src/writer.rs` | writes the frames of both formats |
| `src/invalid.rs` | finds the time ranges in which signals have invalid values |
| `src/columns.rs` | the frames by column, ready for Arrow |
| `src/lib.rs` | what Python sees: `BlfReader` and `AscReader` for `app/parsers/can_log.py`, `Writer` for `app/parsers/can_writer.py`, `InvalidValues` for `app/processing/native_values.py` |

Measured with 1.3 million frames of CAN and CAN FD, on 4 cores:

| | Python | Rust |
|---|---|---|
| Import BLF | 6.7 s | 0.9 s |
| Import ASC | 15.6 s | 1.2 s |
| Write BLF | 5.6 s | 0.9 s |
| Write ASC | 6.6 s | 0.8 s |

The checks of a recording with 10 million frames and 85 messages take 2.8 s instead of 6.0 s, because invalid values are found in Rust. Counters and checksums are checked with NumPy.

- **Python does what is rare:** LIN, FlexRay and Ethernet, and every line of an ASC file that is not exactly as Vector tools write it, such as error frames and the states of
  the controllers. So recordings with many of them gain less. It also writes the beginning and the end of a file.
  NumPy checks signals with 16-bit floats, those that are spread over 9 bytes or do not fit into the message, and names of values that are not in 64 bits with a sign.
- **Optional:** without this package, Python does everything, with the same result.
- **Python is the reference.** `tests/test_native.py` compares both, also with damaged files. After a change of `FRAME_SCHEMA`, change `columns.rs`.

## Build

The Docker image builds it by itself. It loads the compiler from Docker Hub and the packages from crates.io, so a proxy has to allow both. To develop, install
Rust 1.88 or newer from [rustup.rs](https://rustup.rs), then in `backend`:

```bash
pip install ./native        # again after each change
pytest tests/test_native.py
```

CI also runs `cargo fmt --check` and `cargo clippy -- -D warnings` in this folder.
