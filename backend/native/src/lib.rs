//! The parts of Meadas that are too slow in Python. See README.md in this folder.

mod blf;
mod columns;

use pyo3::prelude::*;

#[pymodule]
mod meadas_native {
    use std::path::PathBuf;

    use pyo3::prelude::*;
    use pyo3::pybacked::PyBackedBytes;
    use pyo3::types::PyBytes;

    use crate::blf::{Others, Reader};
    use crate::columns::{Columns, Row};

    /// Reads the frames of a BLF file. app/parsers/can_log.py uses it.
    #[pyclass]
    struct BlfReader {
        reader: Reader,
        others: PythonOthers,
        done: bool,
        /// Why reading has ended before the end of the file
        #[pyo3(get)]
        failure: Option<String>,
    }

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
            Ok(Self {
                reader: Reader::open(&path, start)?,
                others: PythonOthers { kinds: other_kinds, read: read_other },
                done: false,
                failure: None,
            })
        }

        /// About `rows` frames: how many, and the content of each column. The one of the data is
        /// its offsets, and then all bytes. None: there are no more, and `failure` can say why.
        fn read<'py>(
            &mut self,
            py: Python<'py>,
            rows: usize,
        ) -> Option<(usize, Vec<Bound<'py, PyBytes>>)> {
            if self.done {
                return None;
            }
            // Others can work meanwhile, for example the thread that says that the job is alive.
            let found = py.detach(|| {
                let mut found = Columns::new(rows);
                match self.reader.read(rows, &mut found, &mut self.others) {
                    Ok(more) => self.done = !more,
                    Err(why) => (self.done, self.failure) = (true, Some(why)),
                }
                found
            });
            (found.rows > 0).then(|| (found.rows, buffers(py, &found)))
        }

        /// How many bytes of the file were read
        #[getter]
        fn position(&self) -> u64 {
            self.reader.position
        }

        /// Of the CAN controllers: time in ns, channel, both error counters, code and state
        #[getter]
        fn states(&self) -> Vec<(i64, u16, u8, u8, u32, Option<u8>)> {
            let of = |x: &crate::blf::State| {
                (x.t_ns, x.channel, x.tx_errors, x.rx_errors, x.code, x.chip_state)
            };
            self.reader.states.iter().map(of).collect()
        }
    }

    /// In the order of `FRAME_SCHEMA`
    fn buffers<'py>(py: Python<'py>, x: &Columns) -> Vec<Bound<'py, PyBytes>> {
        let all = [
            &x.t_ns,
            &x.channel,
            &x.can_id,
            &x.extended,
            &x.fd,
            &x.brs,
            &x.esi,
            &x.remote,
            &x.error,
            &x.rx,
            &x.dlc,
            &x.offsets,
            &x.data,
            &x.error_type,
            &x.error_place,
            &x.length_ns,
            &x.length_bits,
            &x.timing,
            &x.data_timing,
        ];
        all.map(|column| PyBytes::new(py, column)).into()
    }

    /// LIN, FlexRay and Ethernet are rare enough for Python: app/parsers/bus_frames.py
    struct PythonOthers {
        kinds: Vec<u32>,
        read: Py<PyAny>,
    }

    type BusFrame = (i16, i64, PyBackedBytes, bool, u8, bool);

    impl Others for PythonOthers {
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
}
