//! Reading the objects of a BLF file.
//!
//! The reference is `_BlfReader` in app/parsers/can_log.py, with python-can below it. Both have to
//! give the same rows, also for a damaged file: tests/test_native.py compares them.
//!
//! The file is a row of containers. What is in them, one after the other, is a stream of objects:
//! one object can begin in one container and go on in the next.

use std::fs::File;
use std::io::{BufReader, Read, Seek, SeekFrom};
use std::path::Path;

use flate2::{Decompress, FlushDecompress, Status};

use crate::columns::{Columns, Row};

const SIGNATURE: &[u8; 4] = b"LOBJ";

// Types of objects
const CAN_MESSAGE: u32 = 1;
const CAN_ERROR: u32 = 2; // the oldest one, which only has the channel
const LOG_CONTAINER: u32 = 10;
const DRIVER_ERROR: u32 = 31;
const CAN_ERROR_EXT: u32 = 73;
const DRIVER_ERROR_EXT: u32 = 74;
const CAN_MESSAGE2: u32 = 86;
const CAN_FD_MESSAGE: u32 = 100;
const CAN_FD_MESSAGE_64: u32 = 101;
const CAN_FD_ERROR_64: u32 = 104;

// Sizes of their contents
const CAN_MESSAGE_SIZE: usize = 16;
const CAN_ERROR_EXT_SIZE: usize = 32;
const CAN_FD_MESSAGE_SIZE: usize = 84;
const CAN_FD_MESSAGE_64_SIZE: usize = 40; // without the data
const CAN_FD_ERROR_64_SIZE: usize = 44; // without the data

const BASE_HEADER: usize = 16;
const TEN_MICROSECONDS: u32 = 1; // unit of the time, otherwise nanoseconds

const NOT_COMPRESSED: u16 = 0;
const ZLIB: u16 = 2;
/// How much is unpacked before the memory has to grow
const STEP: usize = 128 << 10;

/// Number of bytes of a CAN FD frame, by its DLC
const FD_LENGTHS: [u16; 16] = [0, 1, 2, 3, 4, 5, 6, 7, 8, 12, 16, 20, 24, 32, 48, 64];

/// What a CAN controller of the logger said about itself. The state is calculated in Python.
pub struct State {
    pub t_ns: i64,
    pub channel: u16,
    pub tx_errors: u8,
    pub rx_errors: u8,
    pub code: u32,
    pub chip_state: Option<u8>,
}

/// Reads an object of a bus other than CAN, by its type and content, and adds its rows.
pub trait Others {
    fn has(&self, kind: u32) -> bool;
    fn read(
        &mut self,
        kind: u32,
        content: &[u8],
        t_ns: i64,
        out: &mut Columns,
    ) -> Result<(), String>;
}

pub struct Reader {
    file: BufReader<File>,
    /// How much of the file was read
    pub position: u64,
    /// What was unpacked, from the last object that is not complete yet
    data: Vec<u8>,
    at: usize,
    pub states: Vec<State>,
}

impl Reader {
    /// `start`: where the first container is, behind the header of the file.
    pub fn open(path: &Path, start: u64) -> std::io::Result<Self> {
        let mut file = BufReader::with_capacity(1 << 20, File::open(path)?);
        file.seek(SeekFrom::Start(start))?;
        Ok(Self { file, position: start, data: Vec::new(), at: 0, states: Vec::new() })
    }

    /// Adds rows until there are `rows` or a few more. False: this was the end of the file.
    /// After an error, the rows before the damaged place are there.
    pub fn read(
        &mut self,
        rows: usize,
        out: &mut Columns,
        others: &mut impl Others,
    ) -> Result<bool, String> {
        while !out.is_full(rows) {
            let Some(object) = Object::find(&self.data, self.at)? else {
                if !self.next_container()? {
                    return Ok(false);
                }
                continue;
            };
            self.at = object.end;
            if object.version != 1 && object.version != 2 {
                continue;
            }
            match object.kind {
                CAN_MESSAGE | CAN_MESSAGE2 => out.push(&object.can_message()?),
                CAN_FD_MESSAGE => out.push(&object.can_fd_message()?),
                CAN_FD_MESSAGE_64 => out.push(&object.can_fd_message_64()?),
                CAN_ERROR => out.push(&object.can_error()?),
                CAN_ERROR_EXT => out.push(&object.can_error_ext()?),
                CAN_FD_ERROR_64 => out.push(&object.can_fd_error_64()?),
                DRIVER_ERROR | DRIVER_ERROR_EXT => self.states.extend(object.state()),
                kind if others.has(kind) => {
                    others.read(kind, object.content(), object.t_ns(), out)?;
                }
                _ => {}
            }
        }
        Ok(true)
    }

    /// Unpacks the next container behind what is left of the one before. False: there is none.
    fn next_container(&mut self) -> Result<bool, String> {
        loop {
            let head = self.take(BASE_HEADER as u64)?;
            if head.is_empty() {
                return Ok(false);
            }
            if head.len() < BASE_HEADER {
                return Err("The file ends too early".into());
            }
            if &head[..4] != SIGNATURE {
                return Err("Could not find next object".into());
            }
            let size = u32_at(&head, 8);
            // A size that cannot be right: everything that is left, as python-can does it.
            let body =
                self.take(size.checked_sub(BASE_HEADER as u32).map_or(u64::MAX, u64::from))?;
            self.take(u64::from(size % 4))?;
            if u32_at(&head, 12) != LOG_CONTAINER {
                continue;
            }
            let Some((about, content)) = body.split_at_checked(16) else {
                return Err("The file ends too early".into());
            };
            let method = u16_at(about, 0);
            if method != NOT_COMPRESSED && method != ZLIB {
                continue;
            }
            self.data.drain(..self.at);
            self.at = 0;
            if method == ZLIB {
                unpack(content, &mut self.data)?;
            } else {
                self.data.extend(content);
            }
            return Ok(true);
        }
    }

    /// The next bytes of the file. Fewer at its end.
    fn take(&mut self, size: u64) -> Result<Vec<u8>, String> {
        let mut found = Vec::new();
        let read = self.file.by_ref().take(size).read_to_end(&mut found);
        self.position += read.map_err(|e| e.to_string())? as u64;
        Ok(found)
    }
}

/// Of a container that is cut off, what is there. Of a damaged one, nothing.
fn unpack(content: &[u8], out: &mut Vec<u8>) -> Result<(), String> {
    let before = out.len();
    let mut zlib = Decompress::new(true);
    loop {
        if out.capacity() - out.len() < STEP {
            out.reserve(STEP);
        }
        let done = (zlib.total_in(), zlib.total_out());
        match zlib.decompress_vec(&content[done.0 as usize..], out, FlushDecompress::None) {
            Ok(Status::StreamEnd) => return Ok(()),
            Ok(_) if done == (zlib.total_in(), zlib.total_out()) => return Ok(()),
            Ok(_) => {}
            Err(e) => {
                out.truncate(before);
                return Err(format!("Could not unpack the data: {e}"));
            }
        }
    }
}

struct Object<'a> {
    /// Everything that was unpacked
    stream: &'a [u8],
    start: usize,
    end: usize,
    /// As the object says. Its fixed parts are read from where they are in its version.
    header: usize,
    version: u16,
    kind: u32,
}

impl<'a> Object<'a> {
    /// The next one from `at` on. None: it is not complete yet.
    fn find(stream: &'a [u8], at: usize) -> Result<Option<Self>, String> {
        // There can be some bytes in between, so that the next one begins at an even place.
        let near = &stream[at..stream.len().min(at + 8)];
        let Some(gap) = near.windows(4).position(|x| x == SIGNATURE) else {
            let complete = near.len() == 8;
            return if complete { Err("Could not find next object".into()) } else { Ok(None) };
        };
        let start = at + gap;
        if start + BASE_HEADER > stream.len() {
            return Ok(None);
        }
        let size = u32_at(stream, start + 8);
        if (size as usize) < BASE_HEADER {
            return Err(format!("Invalid object size {size}"));
        }
        let found = Self {
            stream,
            start,
            end: start + size as usize,
            header: u16_at(stream, start + 4).into(),
            version: u16_at(stream, start + 6),
            kind: u32_at(stream, start + 12),
        };
        if found.end > stream.len() {
            return Ok(None);
        }
        let least = found.fields() - start + found.least_content();
        if (found.version == 1 || found.version == 2) && (size as usize) < least {
            let kind = found.kind;
            return Err(format!("Invalid object size {size} for type {kind} (minimum {least})"));
        }
        Ok(Some(found))
    }

    fn least_content(&self) -> usize {
        match self.kind {
            CAN_MESSAGE | CAN_MESSAGE2 => CAN_MESSAGE_SIZE,
            CAN_ERROR_EXT => CAN_ERROR_EXT_SIZE,
            CAN_FD_MESSAGE => CAN_FD_MESSAGE_SIZE,
            CAN_FD_MESSAGE_64 => CAN_FD_MESSAGE_64_SIZE,
            CAN_FD_ERROR_64 => CAN_FD_ERROR_64_SIZE,
            _ => 0,
        }
    }

    /// Where the content begins by the version. `find` has checked that the least content is there.
    fn fields(&self) -> usize {
        self.start + if self.version == 2 { 40 } else { 32 }
    }

    /// The content by the size of the header
    fn content(&self) -> &'a [u8] {
        self.stream.get(self.start + self.header..self.end).unwrap_or_default()
    }

    /// None: more than fits into 64 bits
    fn time(&self) -> Option<i64> {
        let unit = u32_at(self.stream, self.start + 16);
        let factor = if unit == TEN_MICROSECONDS { 10_000 } else { 1 };
        let t = u64_at(self.stream, self.start + 24).checked_mul(factor)?;
        i64::try_from(t).ok()
    }

    fn t_ns(&self) -> i64 {
        self.time().unwrap_or(i64::MIN) // as NumPy does it with such a time
    }

    fn can_message(&self) -> Result<Row<'a>, String> {
        let (d, at) = (self.stream, self.fields());
        let (flags, dlc) = (d[at + 2], d[at + 3]);
        let remote = flags & 0x80 != 0;
        let mut row = Row {
            remote,
            rx: flags & 1 == 0,
            dlc: dlc.into(),
            data: if remote { &[] } else { &d[at + 8..at + 8 + usize::from(dlc.min(8))] },
            ..self.row(u16_at(d, at), u32_at(d, at + 4))?
        };
        // The newer one can have the length behind the data.
        if self.kind == CAN_MESSAGE2
            && let Some(more) = self.content().get(16..21)
        {
            (row.length_ns, row.length_bits) = (u32_at(more, 0), more[4].into());
        }
        Ok(row)
    }

    fn can_fd_message(&self) -> Result<Row<'a>, String> {
        let (d, at) = (self.stream, self.fields());
        let (flags, fd_flags, valid) = (d[at + 2], d[at + 13], usize::from(d[at + 14]));
        let remote = flags & 0x80 != 0;
        Ok(Row {
            fd: fd_flags & 1 != 0,
            brs: fd_flags & 2 != 0,
            esi: fd_flags & 4 != 0,
            remote,
            rx: flags & 1 == 0,
            dlc: fd_length(d[at + 3]),
            data: if remote { &[] } else { &d[at + 20..at + 20 + valid.min(64)] },
            length_ns: self.content().get(8..12).map_or(0, |x| u32_at(x, 0)),
            ..self.row(u16_at(d, at), u32_at(d, at + 4))?
        })
    }

    fn can_fd_message_64(&self) -> Result<Row<'a>, String> {
        let (d, at) = (self.stream, self.fields());
        let flags = u32_at(d, at + 12);
        let remote = flags & 0x10 != 0;
        let (data, padding) =
            if remote { (&[][..], 0) } else { self.fd_data(CAN_FD_MESSAGE_64_SIZE, d[at + 35]) };
        let measured = self.content().get(..24);
        Ok(Row {
            fd: flags & 0x1000 != 0,
            brs: flags & 0x2000 != 0,
            esi: flags & 0x4000 != 0,
            remote,
            rx: d[at + 34] == 0,
            dlc: fd_length(d[at + 1]),
            data,
            padding,
            length_ns: measured.map_or(0, |x| u32_at(x, 8)),
            timing: measured.map_or(0, |x| u32_at(x, 16)),
            data_timing: measured.map_or(0, |x| u32_at(x, 20)),
            ..self.row(d[at].into(), u32_at(d, at + 4))?
        })
    }

    /// The data behind the fields, and how many bytes are missing: the frame can say that it has
    /// more than were recorded.
    fn fd_data(&self, fields: usize, more_at: u8) -> (&'a [u8], usize) {
        let at = self.fields();
        let valid = usize::from(self.stream[at + 2]);
        let whole = if more_at == 0 { self.end - self.start } else { more_at.into() };
        let size = valid.min(whole.saturating_sub(self.header + fields));
        let from = at + fields;
        let data = &self.stream[from..self.stream.len().min(from + size)];
        (data, valid - data.len())
    }

    fn can_error(&self) -> Result<Row<'a>, String> {
        let channel = self.content().get(..2).map_or(0, |x| u16_at(x, 0));
        Ok(Row { error: true, ..self.row(channel, 0)? })
    }

    fn can_error_ext(&self) -> Result<Row<'a>, String> {
        let (d, at) = (self.stream, self.fields());
        let dlc = d[at + 10];
        let known = self.content().get(..CAN_ERROR_EXT_SIZE);
        let (error_type, error_place) =
            known.map_or((0, 0), |x| from_registers(u32_at(x, 4), x[8], u16_at(x, 20)));
        Ok(Row {
            error: true,
            dlc: dlc.into(),
            data: &d[at + 24..at + 24 + usize::from(dlc.min(8))],
            error_type,
            error_place,
            ..self.row(u16_at(d, at), u32_at(d, at + 16))?
        })
    }

    fn can_fd_error_64(&self) -> Result<Row<'a>, String> {
        let (d, at) = (self.stream, self.fields());
        let (dlc, flags) = (d[at + 1], u16_at(d, at + 8));
        let fd = flags & 1 != 0 || d[at + 2] > 8;
        let (data, padding) = self.fd_data(CAN_FD_ERROR_64_SIZE, d[at + 10]);
        let known = self.content().get(..CAN_FD_ERROR_64_SIZE);
        let (error_type, error_place) =
            known.map_or((0, 0), |x| from_registers(u16_at(x, 4).into(), x[3], u16_at(x, 6)));
        Ok(Row {
            fd,
            brs: fd && flags & 2 != 0,
            esi: fd && flags & 4 != 0,
            error: true,
            dlc: if fd { fd_length(dlc) } else { dlc.min(8).into() },
            data,
            padding,
            error_type,
            error_place,
            ..self.row(d[at].into(), u32_at(d, at + 12))?
        })
    }

    /// What all frames have
    fn row(&self, channel: u16, identifier: u32) -> Result<Row<'a>, String> {
        Ok(Row {
            t_ns: self.t_ns(),
            channel: channel.try_into().map_err(|_| format!("Invalid channel {channel}"))?,
            can_id: (identifier & 0x1FFF_FFFF).into(),
            extended: identifier & 0x8000_0000 != 0,
            rx: true,
            ..Row::default()
        })
    }

    fn state(&self) -> Option<State> {
        let x = self.content();
        let fields = x.get(..8)?;
        Some(State {
            t_ns: self.time()?,
            channel: u16_at(fields, 0),
            tx_errors: fields[2],
            rx_errors: fields[3],
            code: u32_at(fields, 4),
            // After the code: flags (4 bytes), state
            chip_state: x.get(12).copied().filter(|_| self.kind == DRIVER_ERROR_EXT),
        })
    }
}

fn fd_length(dlc: u8) -> u16 {
    FD_LENGTHS.get(usize::from(dlc)).copied().unwrap_or(64)
}

/// As in app/domain/can_errors.py: index in `TYPES`, key in `PLACES` or 0
fn from_registers(flags: u32, ecc: u8, extended: u16) -> (u8, u8) {
    const SJA1000: u32 = 1;
    const CAN_CORE: u32 = 2;
    const CAN_TYPES: u8 = 11;
    if flags & CAN_CORE != 0 {
        let kind = (extended >> 6 & 0x3F) as u8 + 1;
        return (if kind < CAN_TYPES { kind } else { 0 }, 0);
    }
    if flags & SJA1000 != 0 { ((ecc >> 6) + 1, ecc & 0x1F) } else { (0, 0) }
}

fn bytes_at<const N: usize>(data: &[u8], at: usize) -> [u8; N] {
    std::array::from_fn(|i| data[at + i])
}

fn u16_at(data: &[u8], at: usize) -> u16 {
    u16::from_le_bytes(bytes_at(data, at))
}

fn u32_at(data: &[u8], at: usize) -> u32 {
    u32::from_le_bytes(bytes_at(data, at))
}

fn u64_at(data: &[u8], at: usize) -> u64 {
    u64::from_le_bytes(bytes_at(data, at))
}
