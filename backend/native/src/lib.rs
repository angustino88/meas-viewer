//! The parts of Meadas that are too slow in Python. See README.md in this folder.

mod asc;
mod blf;
mod columns;
mod invalid;
mod writer;

use pyo3::prelude::*;

#[pymodule]
mod meadas_native {
    use std::path::PathBuf;

    use pyo3::exceptions::PyValueError;
    use pyo3::prelude::*;
    use pyo3::pybacked::PyBackedBytes;
    use pyo3::types::PyBytes;

    use crate::columns::{Columns, Row, Source, Table};
    use crate::{asc, blf, invalid, writer};

    type Batch<'py> = (usize, Vec<Bound<'py, PyBytes>>);

    /// What both readers do in the same way
    struct Frames<S> {
        source: S,
        done: bool,
        failure: Option<String>,
    }

    impl<S: Source> Frames<S> {
        fn of(source: S) -> Self {
            Self { source, done: false, failure: None }
        }

        fn read<'py>(&mut self, py: Python<'py>, rows: usize) -> Option<Batch<'py>> {
            if self.done {
                return None;
            }
            // Others can work meanwhile, for example the thread that says that the job is alive.
            let found = py.detach(|| {
                let mut found = Columns::new(rows);
                match self.source.read(rows, &mut found) {
                    Ok(more) => self.done = !more,
                    Err(why) => (self.done, self.failure) = (true, Some(why)),
                }
                found
            });
            let buffers = || found.all().map(|column| PyBytes::new(py, column)).into();
            (found.rows > 0).then(|| (found.rows, buffers()))
        }
    }

    /// Reads the frames of a BLF file. app/parsers/can_log.py uses it.
    #[pyclass]
    struct BlfReader(Frames<blf::Reader<OtherObjects>>);

    #[pymethods]
    impl BlfReader {
        /// `start`: where the header of the file ends. `other_kinds`: types of objects of other
        /// buses. For each of them, `read_other` gets the type and the content, and returns a list
        /// of (channel, identifier, data, rx, error type, empty), as `BusFrame`.
        #[new]
        fn new(
            path: PathBuf,
            start: u64,
            other_kinds: Vec<u32>,
            read_other: Py<PyAny>,
        ) -> PyResult<Self> {
            let others = OtherObjects { kinds: other_kinds, read: read_other };
            Ok(Self(Frames::of(blf::Reader::open(&path, start, others)?)))
        }

        /// About `rows` frames: how many, and the content of each column. The one of the data is
        /// its offsets, and then all bytes. None: there are no more, and `failure` can say why.
        fn read<'py>(&mut self, py: Python<'py>, rows: usize) -> Option<Batch<'py>> {
            self.0.read(py, rows)
        }

        /// Why reading has ended before the end of the file
        #[getter]
        fn failure(&self) -> Option<&str> {
            self.0.failure.as_deref()
        }

        /// How many bytes of the file were read
        #[getter]
        fn position(&self) -> u64 {
            self.0.source.position()
        }

        /// Of the CAN controllers: time in ns, channel, both error counters, code and state
        #[getter]
        fn states(&self) -> Vec<(i64, u16, u8, u8, u32, Option<u8>)> {
            let of = |x: &blf::State| {
                (x.t_ns, x.channel, x.tx_errors, x.rx_errors, x.code, x.chip_state)
            };
            self.0.source.states.iter().map(of).collect()
        }
    }

    /// Reads the frames of an ASC file. app/parsers/can_log.py uses it.
    #[pyclass]
    struct AscReader(Frames<asc::Reader<OtherLines>>);

    #[pymethods]
    impl AscReader {
        /// `header`: number of lines at the start of the file that Python has read. `read_line`
        /// gets a line that is not a usual one, and the time before it in seconds. It returns the
        /// time after it, and its rows as in `FRAME_SCHEMA`, from the channel on.
        #[new]
        fn new(
            path: PathBuf,
            header: u64,
            decimal: bool,
            relative: bool,
            read_line: Py<PyAny>,
        ) -> PyResult<Self> {
            let others = OtherLines { read: read_line };
            Ok(Self(Frames::of(asc::Reader::open(&path, header, decimal, relative, others)?)))
        }

        /// As in `BlfReader`
        fn read<'py>(&mut self, py: Python<'py>, rows: usize) -> Option<Batch<'py>> {
            self.0.read(py, rows)
        }

        #[getter]
        fn failure(&self) -> Option<&str> {
            self.0.failure.as_deref()
        }

        #[getter]
        fn position(&self) -> u64 {
            self.0.source.position()
        }
    }

    /// LIN, FlexRay and Ethernet are rare enough for Python: app/parsers/bus_frames.py
    struct OtherObjects {
        kinds: Vec<u32>,
        read: Py<PyAny>,
    }

    type BusFrame = (i16, i64, PyBackedBytes, bool, u8, bool);

    impl blf::Others for OtherObjects {
        fn has(&self, kind: u32) -> bool {
            self.kinds.contains(&kind)
        }

        fn read(
            &mut self,
            kind: u32,
            content: &[u8],
            t_ns: i64,
            out: &mut Columns,
        ) -> Result<(), String> {
            Python::attach(|py| {
                let content = PyBytes::new(py, content);
                let frames: Vec<BusFrame> = self.read.call1(py, (kind, content))?.extract(py)?;
                for (channel, can_id, data, rx, error_type, empty) in &frames {
                    out.push(&Row {
                        t_ns,
                        channel: *channel,
                        can_id: *can_id,
                        remote: *empty,
                        error: *error_type != 0,
                        rx: *rx,
                        dlc: data.len().try_into().unwrap_or(u16::MAX),
                        data,
                        error_type: *error_type,
                        ..Row::default()
                    });
                }
                Ok(())
            })
            .map_err(|e: PyErr| e.to_string())
        }
    }

    /// `_AscLines` in app/parsers/can_log.py
    struct OtherLines {
        read: Py<PyAny>,
    }

    impl asc::Others for OtherLines {
        fn read(&mut self, line: &[u8], elapsed: f64, out: &mut Columns) -> Result<f64, String> {
            Python::attach(|py| {
                let line = String::from_utf8_lossy(line);
                let found = self.read.call1(py, (line, elapsed))?;
                let (t, rows): (f64, Vec<Bound<'_, PyAny>>) = found.extract(py)?;
                for row in rows {
                    let data: PyBackedBytes = row.get_item(10)?.extract()?;
                    out.push(&Row {
                        t_ns: crate::columns::nanoseconds(t),
                        channel: row.get_item(0)?.extract()?,
                        can_id: row.get_item(1)?.extract()?,
                        extended: row.get_item(2)?.extract()?,
                        fd: row.get_item(3)?.extract()?,
                        brs: row.get_item(4)?.extract()?,
                        esi: row.get_item(5)?.extract()?,
                        remote: row.get_item(6)?.extract()?,
                        error: row.get_item(7)?.extract()?,
                        rx: row.get_item(8)?.extract()?,
                        dlc: row.get_item(9)?.extract()?,
                        data: &data,
                        padding: 0,
                        error_type: row.get_item(11)?.extract()?,
                        error_place: row.get_item(12)?.extract()?,
                        length_ns: row.get_item(13)?.extract()?,
                        length_bits: row.get_item(14)?.extract()?,
                        timing: row.get_item(15)?.extract()?,
                        data_timing: row.get_item(16)?.extract()?,
                    });
                }
                Ok(t)
            })
            .map_err(|e: PyErr| e.to_string())
        }
    }

    /// An `OSError` is from the system, for example because the disk is full.
    fn why(e: std::io::Error) -> PyErr {
        match e.raw_os_error() {
            Some(_) => e.into(),
            None => PyValueError::new_err(e.to_string()),
        }
    }

    /// Writes frames behind the header of a BLF or ASC file. app/parsers/can_writer.py uses it.
    #[pyclass]
    struct Writer(Option<writer::Writer>);

    #[pymethods]
    impl Writer {
        /// `others`: what comes between the frames, sorted by time. Time in ns, type of the object
        /// (only for BLF) and content.
        #[new]
        fn new(path: PathBuf, blf: bool, others: Vec<writer::Other>) -> PyResult<Self> {
            let format =
                if blf { writer::Format::Blf(Default::default()) } else { writer::Format::Asc };
            Ok(Self(Some(writer::Writer::open(&path, format, others)?)))
        }

        /// The columns are as those that the readers return.
        fn write(
            &mut self,
            py: Python<'_>,
            rows: usize,
            columns: Vec<PyBackedBytes>,
        ) -> PyResult<()> {
            let writer = self.0.as_mut().ok_or_else(|| PyValueError::new_err("It is closed"))?;
            let wrong = || std::io::Error::other("The columns do not fit together");
            py.detach(|| {
                let table = Table::new(rows, columns).ok_or_else(wrong)?;
                (0..table.rows).try_for_each(|i| writer.frame(&table.row(i).ok_or_else(wrong)?))
            })
            .map_err(why)
        }

        /// Returns for BLF: number of objects, bytes before packing, and the last time.
        fn finish(&mut self, py: Python<'_>) -> PyResult<(u32, u64, u64)> {
            let writer = self.0.take().ok_or_else(|| PyValueError::new_err("It is closed"))?;
            py.detach(|| writer.finish()).map_err(why)
        }
    }

    // The three below are NamedTuples of app/processing/native_values.py, which says what is in
    // them.

    #[derive(FromPyObject)]
    struct Bits {
        byte: usize,
        right: u32,
        big_endian: bool,
        last: usize,
        kind: String,
        length: u32,
    }

    #[derive(FromPyObject)]
    struct Page {
        inside: Option<usize>,
        multiplexer: Bits,
        numbers: Vec<i64>,
    }

    #[derive(FromPyObject)]
    struct Values {
        bits: Bits,
        page: Option<usize>,
        whole: Option<(i64, i64)>,
        real: Option<(f64, f64)>,
        range: Option<(f64, f64)>,
        reserved: Option<(u64, u64)>,
        names: Vec<(i64, bool)>,
    }

    impl Bits {
        fn read(self) -> PyResult<invalid::Bits> {
            let kind = match self.kind.as_str() {
                "unsigned" => invalid::Kind::Unsigned,
                "signed" => invalid::Kind::Signed,
                "float" => invalid::Kind::Float,
                "double" => invalid::Kind::Double,
                other => return Err(PyValueError::new_err(format!("Unknown kind {other}"))),
            };
            let Self { byte, right, big_endian, last, length, .. } = self;
            Ok(invalid::Bits { byte, right, big_endian, last, kind, length })
        }
    }

    impl Page {
        fn read(self) -> PyResult<invalid::Page> {
            let (inside, numbers) = (self.inside, self.numbers);
            Ok(invalid::Page { inside, multiplexer: self.multiplexer.read()?, numbers })
        }
    }

    impl Values {
        fn read(mut self) -> PyResult<invalid::Signal> {
            self.names.sort_unstable();
            let scaling = match (self.whole, self.real) {
                (Some((scale, offset)), _) => invalid::Scaling::Whole(scale, offset),
                (_, Some((scale, offset))) => invalid::Scaling::Real(scale, offset),
                _ => invalid::Scaling::None,
            };
            Ok(invalid::Signal {
                bits: self.bits.read()?,
                page: self.page,
                scaling,
                range: self.range,
                reserved: self.reserved,
                names: self.names,
            })
        }
    }

    /// Of a NumPy array with int64
    fn numbers(content: &[u8]) -> impl ExactSizeIterator<Item = i64> {
        content.as_chunks().0.iter().map(|x| i64::from_ne_bytes(*x))
    }

    /// Frames, those with an invalid value, the last time, the time range that is still open, the
    /// number of those that have ended, and the longest of them
    type Found = (u64, u64, i64, Option<(i64, f64, u8)>, u64, Vec<invalid::Range>);

    /// Finds the invalid values of one message. app/processing/checks.py uses it.
    #[pyclass]
    struct InvalidValues(invalid::Check);

    #[pymethods]
    impl InvalidValues {
        /// `length`: bytes of the message
        #[new]
        fn new(length: usize, pages: Vec<Page>, signals: Vec<Values>) -> PyResult<Self> {
            let pages = pages.into_iter().map(Page::read).collect::<PyResult<_>>()?;
            let signals = signals.into_iter().map(Values::read).collect::<PyResult<_>>()?;
            invalid::Check::new(length, pages, signals)
                .map(Self)
                .ok_or_else(|| PyValueError::new_err("A signal does not fit into the message"))
        }

        /// The next frames, in the order of time. Three arrays with int64: the times, where the
        /// data of each frame begins in `content`, and its size.
        fn add(
            &mut self,
            py: Python<'_>,
            t_ns: PyBackedBytes,
            starts: PyBackedBytes,
            sizes: PyBackedBytes,
            content: PyBackedBytes,
        ) -> PyResult<()> {
            py.detach(|| {
                let (t_ns, starts, sizes) = (numbers(&t_ns), numbers(&starts), numbers(&sizes));
                if t_ns.len() != starts.len() || t_ns.len() != sizes.len() {
                    return None;
                }
                for ((t, start), size) in t_ns.zip(starts).zip(sizes) {
                    let start = usize::try_from(start).ok()?;
                    let end = start.checked_add(usize::try_from(size).ok()?)?;
                    self.0.add(t, content.get(start..end)?);
                }
                Some(())
            })
            .ok_or_else(|| PyValueError::new_err("The arrays do not fit together"))
        }

        /// For each signal
        fn found(&self) -> Vec<Found> {
            let of =
                |x: &invalid::Found| (x.frames, x.bad, x.last, x.open, x.count, x.longest.clone());
            self.0.found().map(of).collect()
        }
    }
}
