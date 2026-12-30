//! Reading the lines of an ASC file.
//!
//! The reference is `_AscReader` in app/parsers/can_log.py, with python-can below it. This only
//! reads the frames of CAN and CAN FD that are written as Vector tools do it. Every other line
//! that can mean something goes to Python, so that there is only one place for what is unusual:
//! when in doubt, `usual` has to return None.

use std::fs::File;
use std::io::{BufRead, BufReader};
use std::path::Path;

use crate::columns::{Columns, Row, Source, nanoseconds};

/// Reads any line, and adds its rows.
pub trait Others: Send {
    /// `elapsed`: the time before this line. Returns the one after it. Both in seconds, and only
    /// used for files whose times are relative.
    fn read(&mut self, line: &[u8], elapsed: f64, out: &mut Columns) -> Result<f64, String>;
}

pub struct Reader<O> {
    file: BufReader<File>,
    position: u64,
    /// Lines of the header that are left
    header: u64,
    /// How identifiers and data are written
    decimal: bool,
    /// The times count from the line before.
    relative: bool,
    elapsed: f64,
    others: O,
}

impl<O: Others> Reader<O> {
    /// `header`: number of lines that Python has read already.
    pub fn open(
        path: &Path,
        header: u64,
        decimal: bool,
        relative: bool,
        others: O,
    ) -> std::io::Result<Self> {
        let file = BufReader::with_capacity(1 << 20, File::open(path)?);
        Ok(Self { file, position: 0, header, decimal, relative, elapsed: 0.0, others })
    }

    fn line(&mut self, line: &[u8], out: &mut Columns) -> Result<(), String> {
        if self.header > 0 {
            self.header -= 1;
            return Ok(());
        }
        let mut data = [0; MOST_BYTES];
        if let Some((t, mut row)) = usual(line, self.decimal, &mut data) {
            self.elapsed = if self.relative { self.elapsed + t } else { t };
            row.t_ns = nanoseconds(self.elapsed);
            out.push(&row);
        } else if matters(line) {
            self.elapsed = self.others.read(line, self.elapsed, out)?;
        }
        Ok(())
    }
}

impl<O: Others> Source for Reader<O> {
    fn read(&mut self, rows: usize, out: &mut Columns) -> Result<bool, String> {
        let mut found = Vec::new();
        while !out.is_full(rows) {
            found.clear();
            let read = self.file.read_until(b'\n', &mut found).map_err(|e| e.to_string())?;
            if read == 0 {
                return Ok(false);
            }
            self.position += read as u64;
            // Python takes "\n", "\r\n" and "\r" as the end of a line.
            let text = found.strip_suffix(b"\n").unwrap_or(&found);
            let text = text.strip_suffix(b"\r").unwrap_or(text);
            for line in text.split(|x| *x == b'\r') {
                self.line(line, out)?;
            }
        }
        Ok(true)
    }

    fn position(&self) -> u64 {
        self.position
    }
}

/// Bytes of a frame of CAN FD
const MOST_BYTES: usize = 64;

/// Only then the words are what Python sees: it knows more kinds of spaces and digits.
fn is_plain(line: &[u8]) -> bool {
    line.iter().all(|x| matches!(x, b'\t' | b' '..=b'~'))
}

fn words(line: &[u8]) -> impl Iterator<Item = &[u8]> {
    line.split(|x| matches!(x, b' ' | b'\t')).filter(|x| !x.is_empty())
}

fn is_time(word: &[u8]) -> bool {
    let mut parts = word.split(|x| *x == b'.');
    let mut digits = || parts.next().is_some_and(is_digits);
    digits() && digits() && parts.next().is_none()
}

fn is_digits(word: &[u8]) -> bool {
    !word.is_empty() && word.iter().all(u8::is_ascii_digit)
}

fn begins(word: Option<&[u8]>, with: &[u8]) -> bool {
    word.and_then(|x| x.get(..with.len())).is_some_and(|x| x.eq_ignore_ascii_case(with))
}

/// False: Python would find nothing in this line, for example in the statistics of the bus.
fn matters(line: &[u8]) -> bool {
    if !is_plain(line) {
        return true;
    }
    let mut words = words(line);
    if !words.next().is_some_and(is_time) {
        return false;
    }
    match words.next() {
        Some(channel) if is_digits(channel) => {
            let (identifier, direction) = (words.next(), words.next());
            begins(identifier, b"errorframe")
                || begins(direction, b"tx")
                || begins(direction, b"rx")
        }
        // The state of a controller, CAN FD, or another bus
        word => begins(word, b"can") || [&b"l"[..], b"fr", b"eth"].iter().any(|x| begins(word, x)),
    }
}

/// The time in seconds and a frame, whose own time is not set.
fn usual<'a>(line: &[u8], decimal: bool, data: &'a mut [u8; MOST_BYTES]) -> Option<(f64, Row<'a>)> {
    if !is_plain(line) {
        return None;
    }
    let mut words = words(line);
    let time = words.next().filter(|x| is_time(x) && x.len() <= 20)?;
    let time: f64 = std::str::from_utf8(time).ok()?.parse().ok().filter(|t| *t < 1e9)?;
    let kind = words.next()?;
    let row = if kind == b"CANFD" {
        can_fd(words, decimal, data)?
    } else {
        classic(words, channel(kind)?, decimal, data)?
    };
    Some((time, row))
}

/// Identifier, direction, `d`, DLC, the bytes, and maybe `Length = 1 BitCount = 2 ID = 3`
fn classic<'a, 'b>(
    mut words: impl Iterator<Item = &'b [u8]>,
    channel: i16,
    decimal: bool,
    data: &'a mut [u8; MOST_BYTES],
) -> Option<Row<'a>> {
    let (can_id, extended) = identifier(words.next()?, decimal)?;
    let rx = is_received(words.next()?)?;
    if words.next()? != b"d" {
        return None;
    }
    // With a DLC of 9 to 15, there are still 8 bytes.
    let size = number(words.next()?, decimal, 2)?.min(8) as usize;
    let data = bytes(&mut words, size, decimal, data)?;
    let mut row = Row { channel, can_id, extended, rx, dlc: size as u16, data, ..Row::default() };
    match words.next() {
        Some(x) if x.eq_ignore_ascii_case(b"length") => {
            let mut value = |name: Option<&[u8]>| {
                let named = name
                    .is_none_or(|x| words.next().is_some_and(|word| word.eq_ignore_ascii_case(x)));
                let equal = words.next()? == b"=";
                number(words.next()?, true, 19).filter(|_| named && equal)
            };
            let (length, bits) = (value(None)?, value(Some(b"bitcount"))?);
            if let (Ok(length), Ok(bits)) = (length.try_into(), bits.try_into()) {
                (row.length_ns, row.length_bits) = (length, bits);
            }
        }
        Some(x) => {
            let has_length = |x: &[u8]| x.windows(6).any(|x| x.eq_ignore_ascii_case(b"length"));
            if has_length(x) || words.any(has_length) {
                return None;
            }
        }
        None => {}
    }
    Some(row)
}

/// Channel, direction, identifier, maybe a name, BRS, ESI, DLC, number of bytes, the bytes,
/// length in ns, length in bits, flags, CRC, bit timing, data bit timing
fn can_fd<'a, 'b>(
    mut words: impl Iterator<Item = &'b [u8]>,
    decimal: bool,
    data: &'a mut [u8; MOST_BYTES],
) -> Option<Row<'a>> {
    const REMOTE: u64 = 0x10;
    const FD: u64 = 0x1000;

    let channel = channel(words.next()?)?;
    let rx = is_received(words.next()?)?;
    let (can_id, extended) = identifier(words.next()?, decimal)?;
    let mut brs = words.next()?;
    if !is_digits(brs) {
        brs = words.next()?; // that was the name
    }
    let esi = words.next()?;
    let dlc = number(words.next()?, decimal, 2)?;
    let size = number(words.next()?, true, 2).filter(|x| *x <= MOST_BYTES as u64)? as usize;
    let data = bytes(&mut words, size, decimal, data)?;

    let length = words.next();
    if size == 0 && length.is_none() {
        return None;
    }
    let flags = words.nth(1).map(|x| number(x, false, 8).ok_or(()));
    let (fd, remote) = match flags {
        None => (true, size == 0), // an older layout
        Some(Err(())) => return None,
        Some(Ok(flags)) => {
            let fd = flags & FD != 0 || size > 8;
            (fd, !fd && flags & REMOTE != 0)
        }
    };
    let mut row = Row {
        channel,
        can_id,
        extended,
        fd,
        brs: fd && brs == b"1",
        esi: fd && esi == b"1",
        remote,
        rx,
        dlc: if remote { dlc as u16 } else { size as u16 },
        data: if remote { &[] } else { data },
        ..Row::default()
    };
    if let (Some(timing), Some(data_timing)) = (words.nth(1), words.next()) {
        let timing = (number(timing, false, 8)?, number(data_timing, false, 8)?);
        if let Ok(length) = number(length?, true, 19)?.try_into() {
            row.length_ns = length;
            (row.timing, row.data_timing) = (timing.0 as u32, timing.1 as u32);
        }
    }
    Some(row)
}

fn channel(word: &[u8]) -> Option<i16> {
    Some(number(word, true, 4)? as i16)
}

fn is_received(word: &[u8]) -> Option<bool> {
    match word {
        b"Rx" => Some(true),
        b"Tx" | b"TxRq" => Some(false),
        _ => None,
    }
}

/// With `x` at its end, it is an extended one.
fn identifier(word: &[u8], decimal: bool) -> Option<(i64, bool)> {
    let short = word.strip_suffix(b"x").or(word.strip_suffix(b"X"));
    let id = number(short.unwrap_or(word), decimal, if decimal { 10 } else { 8 })?;
    Some((id as i64, short.is_some()))
}

fn bytes<'a, 'b>(
    words: &mut impl Iterator<Item = &'b [u8]>,
    size: usize,
    decimal: bool,
    data: &'a mut [u8; MOST_BYTES],
) -> Option<&'a [u8]> {
    let most = if decimal { 3 } else { 2 };
    for x in &mut data[..size] {
        *x = number(words.next()?, decimal, most)?.try_into().ok()?;
    }
    Some(&data[..size])
}

/// Only digits, and not more than `most`, which has to fit into 64 bits
fn number(word: &[u8], decimal: bool, most: usize) -> Option<u64> {
    if word.is_empty() || word.len() > most {
        return None;
    }
    let base = if decimal { 10 } else { 16 };
    word.iter().try_fold(0, |all, x| {
        Some(all * u64::from(base) + u64::from(char::from(*x).to_digit(base)?))
    })
}
