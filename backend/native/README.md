# meadas_native

What is too slow in Python, written in Rust with [PyO3](https://pyo3.rs). So far, this is the reader for BLF files:

| File | Content |
|---|---|
| `src/blf.rs` | unpacks the containers of the file and reads the objects in them |
| `src/columns.rs` | collects the frames by column, ready for Arrow |
| `src/lib.rs` | what Python sees: `BlfReader`, which `app/parsers/can_log.py` uses |

- **CAN and CAN FD** are read here, with error frames and the states of the controllers. For LIN, FlexRay and Ethernet, it calls `app/parsers/bus_frames.py`,
  so recordings with many of these frames gain less.
- **Optional:** without this package, the backend reads BLF files with python-can. The result is the same, but the import takes about 7 times as long.
- **Python is the reference.** `tests/test_native.py` compares both, also with damaged files. After a change of `FRAME_SCHEMA`, change `columns.rs` and `buffers` in `lib.rs`.

## Build

The Docker image builds it by itself. It loads the compiler from Docker Hub and the packages from crates.io, so a company proxy has to allow both. To develop, install
Rust 1.88 or newer from [rustup.rs](https://rustup.rs), then in `backend`:

```bash
pip install ./native        # again after each change
pytest tests/test_native.py
```

CI also runs `cargo fmt --check` and `cargo clippy -- -D warnings` in this folder.
