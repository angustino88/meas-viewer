# Design: how recordings are stored

How Meadas keeps a recording on the server, so that it needs little space and opens fast, and why it has no file format of its own. For people who change this, and for who asks what happens to their files.
**Built in January 2027.** The code is in `backend/app/storage/series_file.py`.

Contents: [In short](#in-short) · [At a glance](#at-a-glance) · [The files](#the-files-of-a-recording) · [Samples](#how-samples-get-small) · [Exact](#every-value-stays-exact) · [Reading](#how-samples-are-read) ·
[Measured](#what-was-measured) · [Not chosen](#what-was-not-chosen) · [Limits](#limits-and-open-points)

## In short

- **The original file is never changed.** A download gives back the same file, bit for bit.
- **Meadas works with a copy in Parquet**, an open format for large tables. It is only on the server, and nobody sees it in the tool.
- **Signals are stored as they were measured:** as whole steps with a factor, and not as decimals. This makes them 2 to 3.5 times smaller than a plain Parquet file.
- **Every value comes back to the last bit.** Where that is not possible, the signal is stored as it is.

## At a glance

![How Meadas stores a recording](pictures/measurement-files.png)

It is drawn with [draw.io](https://app.diagrams.net): [measurement-files.drawio](pictures/measurement-files.drawio). To change it, open this file there, save it, and export it with **File > Export as > PNG** (zoom 200%) over the picture with
the same name.

| Somebody | Meadas reads |
|---|---|
| looks at the list of files | The database. The name and the format are those of the original |
| opens a graph, reads a value, searches or calculates | The Parquet copy |
| exports signals | The Parquet copy. It writes a new CSV or MF4 file with the chosen signals |
| downloads the recording | The original file |

## The files of a recording

All are in the data folder (`DATA_DIR`):

| File | What is in it | When it is made |
|---|---|---|
| `originals/<id>` | The file as it was uploaded | At the upload |
| `processed/<id>/frames.parquet` | All frames of a bus log, or of the buses in an MF4 file | Right after the upload |
| `processed/<id>/groups` | Signals of an MF4, MDF or ByteSoup file | When somebody needs the first signal of a group |
| `processed/<id>/decoded` | Signals of CAN messages, decoded with a DBC or ARXML file | When somebody needs a signal of the message |
| `processed/<id>/computed`, `processed/<id>/uds` | Computed signals, and those of diagnostic messages | When somebody needs them |
| `unpacked/<id>` | Long signals as plain numbers, only for graphs | After the first look at a signal with 50,000 samples or more |

- The originals and the converted data both count for the storage of a person. The unpacked samples do not: they are a cache with a limit (`SAMPLE_CACHE_BYTES`), and can be deleted at any time.
- Signals with the same times share a file. It has the column `t_ns` for the time in nanoseconds, and one column for each signal. Rows are sorted by time.
- Who deletes a recording deletes all of them.

## How samples get small

Most signals were whole numbers when they were recorded. A control unit sends 2215, and the DBC file says that one step is 0.01 °C, so the value is 22.15 °C. As a decimal, this needs 8 bytes, and it looks like noise to a program
that compresses. So Meadas goes back to the whole number:

1. **Steps.** The factor and the offset come from the DBC file, or from the conversion in the MF4 file. `value = whole number × factor + offset`. Both are in the notes of the column in the Parquet file.
2. **Encoding.** Each column gets the one that makes it the smallest. Nobody knows that before, so `write` tries them with 20,000 samples from the middle of the signal.
3. **Compression.** zstd, level 3.

| Kind of column | Encoding | Why |
|---|---|---|
| Time | Differences (`DELTA_BINARY_PACKED`) | The distance between two samples is nearly always the same |
| Whole numbers and steps | Differences, or a list | Most values are close to the one before |
| States, and other signals with few values | A list of the different values (`RLE_DICTIONARY`) | Then each sample is only a very small number |
| Decimals without steps, such as computed signals | Bytes sorted by their place (`BYTE_STREAM_SPLIT`), or a list | The first bytes of the values are alike, the last ones are noise |

A file has parts of 100,000 samples, each with its first and last time. So for a short time range, only the parts that are needed are read.

Frames of bus logs have their own settings, in `backend/app/processing/ingest.py`: differences for the number and the time of a frame, and a list for all other columns but the data.

## Every value stays exact

22.15 cannot be stored exactly as a decimal in a computer, and a factor in a file can be wrong. So `write` trusts nobody:

- It calculates every value back from its whole number, and compares **all bits**. One sample that is different is enough, and the whole signal is stored as decimals.
- This is also so for numbers that are no steps at all: "not a number", infinite, minus zero, and steps above 2⁵³.
- Invalid samples stay invalid.
- Text, and numbers that were whole already, are stored as they are.

`backend/tests/test_series_file.py` compares everything that Meadas calculates, such as graphs, values, statistics, searches and tables, with the same signals in a plain file.

## How samples are read

**Only `series_file` knows how they are packed.** Everything else asks this module:

| Function | For |
|---|---|
| `read`, `SeriesFile` | Samples for PyArrow and NumPy |
| `sql` | The expression of a column for DuckDB |
| `type_of`, `limits` | The type of a signal, and its lowest and highest value, without reading the samples |

Who opens such a file directly gets 2215 instead of 22.15, and no error. So `backend/tests/test_borders.py` has a list of all modules that open Parquet files themselves, and fails when a new one comes.

## What was measured

January 2027, with invented signals and the functions of Meadas, on a server with 4 CPU cores. **Plain Parquet** is how Meadas stored them before, with zstd and the usual settings. The time is the shortest of 5.

| | Plain Parquet | Now |
|---|---|---|
| 12 signals in steps, 1 million samples each | 19.8 MB | **6.5 MB** |
| 12 signals with noise, without steps | 73.0 MB | **38.2 MB** |
| All 1,507 signals of the example `vehicle.blf` | 2.9 MB | **0.8 MB** |
| Draw one whole signal, in steps / with noise | 26 / 28 ms | **19 / 18 ms** |
| Draw 12 whole signals, in steps / with noise | 142 / 165 ms | 143 / **122 ms** |
| Write 12 signals, in steps / with noise | 0.34 / 0.77 s | **0.25 / 0.16 s** |

So the gain is above all space. Real recordings will give other numbers.

The same kind of signals in other formats, 12 signals in steps with 2 million samples each:

| Format | Size | Read one signal |
|---|---|---|
| MF4 | 58 MB | 50 ms |
| MF4, compressed | 24 MB | 135 ms |
| Plain Parquet | 40 MB | 38 ms |
| Parquet with steps and differences | **13 MB** | 17 ms |
| A format of our own, estimated | 12 MB | Not measured |
| Plain numbers, as in `unpacked` | 166 MB | 3 ms |

## What was not chosen

| Idea | Why not |
|---|---|
| **A file format of our own** | About 8% smaller than what is built now. For that, we would have to write and check a reader and a writer, and keep them for many years. A mistake in them could damage measurements |
| Reading the original for each graph | A whole signal of a compressed MF4 file has to be read for each view, and a BLF file from its start to its end. Two people would read the same file twice |
| Converting everything at the upload | A recording can have thousands of signals, and most of them are never opened |
| Deleting the original, and making it again from the copy | Then nobody could prove that a download is the file that was recorded |
| Stronger compression for the frames of bus logs | 6% smaller with level 3, in the example |

## Limits and open points

- **A file can have decimals that were steps once**, for example an MF4 file from a program that has already calculated the values. It does not say the factor, so these signals are stored as decimals.
- **Twelve signals in steps are not drawn faster than before.** They are smaller, but have to be calculated back.
- **One file to share** is an idea, and not decided: a ZIP file with a recording, its DBC files, bookmarks and displays, so that a colleague opens all of it at once.
