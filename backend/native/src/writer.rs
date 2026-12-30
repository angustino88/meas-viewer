//! Writing the frames of CAN and CAN FD into BLF and ASC files.
//!
//! The reference is app/parsers/can_writer.py, which also writes the beginning and the end of the
//! file, and describes the states of the controllers. The lines of an ASC file are the same byte
//! by byte, and so are the objects of a BLF file: tests/test_native.py compares them.

use std::collections::VecDeque;
use std::fs::{File, OpenOptions};
use std::io::{BufWriter, Error, ErrorKind, Result, Write};
use std::path::Path;

use flate2::{Compress, Compression, FlushCompress, Status};

use crate::columns::Row;

/// What is not a frame: time, type of the object (only for BLF) and content
pub type Other = (i64, u32, Vec<u8>);

pub enum Format {
    Asc,
    Blf(Blf),
}

pub struct Writer {
    file: BufWriter<File>,
    format: Format,
    /// Sorted by time
    others: VecDeque<Other>,
}

impl Writer {
    /// The file has its header already.
    pub fn open(path: &Path, format: Format, others: Vec<Other>) -> Result<Self> {
        let file = OpenOptions::new().append(true).open(path)?;
        Ok(Self { file: BufWriter::with_capacity(1 << 20, file), format, others: others.into() })
    }

    /// Sorted by time, like the ones before
    pub fn frame(&mut self, row: &Row) -> Result<()> {
        while self.others.front().is_some_and(|x| x.0 <= row.t_ns) {
            self.others.pop_front().map_or(Ok(()), |x| self.other(&x))?;
        }
        match &mut self.format {
            Format::Asc => asc_frame(&mut self.file, row),
            Format::Blf(blf) => blf.frame(&mut self.file, row),
        }
    }

    fn other(&mut self, (t_ns, kind, content): &Other) -> Result<()> {
        match &mut self.format {
            Format::Asc => asc_time(&mut self.file, *t_ns)
                .and_then(|()| self.file.write_all(content))
                .and_then(|()| self.file.write_all(b"\r\n")),
            Format::Blf(blf) => blf.add(&mut self.file, *kind, &[content], *t_ns),
        }
    }

    /// Everything that is left. For BLF: number of objects, bytes before packing, and last time.
    pub fn finish(mut self) -> Result<(u32, u64, u64)> {
        while let Some(x) = self.others.pop_front() {
            self.other(&x)?;
        }
        let mut about = (0, 0, 0);
        if let Format::Blf(blf) = &mut self.format {
            blf.pack(&mut self.file)?;
            about = (blf.objects, blf.unpacked, blf.last_ns);
        }
        self.file.flush()?;
        Ok(about)
    }
}

/// `can_errors.from_registers` reads the same from it: flags, code and extended code.
fn registers(row: &Row) -> (u8, u8, u16) {
    const SJA1000: u8 = 1;
    const CAN_CORE: u8 = 2;
    const SJA_TYPES: u8 = 4; // kinds of errors that the older register can tell
    match row.error_type {
        0 => (0, 0, 0),
        kind @ 1..=SJA_TYPES => (SJA1000, (kind - 1) << 6 | row.error_place, 0),
        kind => (CAN_CORE, 0, u16::from(kind - 1) << 6),
    }
}

fn dlc_of(length: u16) -> u8 {
    const LONG: [(u16, u8); 6] = [(12, 9), (16, 10), (20, 11), (24, 12), (32, 13), (48, 14)];
    if length <= 8 {
        return length as u8;
    }
    LONG.iter().find(|x| length <= x.0).map_or(15, |x| x.1)
}

// ASC

/// In microseconds, which is all that this format has
fn asc_time(out: &mut impl Write, t_ns: i64) -> Result<()> {
    let t = (t_ns + 500).div_euclid(1000);
    write!(out, "{:4}.{:06} ", t.div_euclid(1_000_000), t.rem_euclid(1_000_000))
}

fn asc_frame(out: &mut impl Write, row: &Row) -> Result<()> {
    asc_time(out, row.t_ns)?;
    let extended = if row.extended { "x" } else { "" };
    let (channel, id) = (row.channel, row.can_id);
    if row.error {
        let (flags, code, more) = registers(row);
        return write!(
            out,
            "{channel}  ErrorFrame Flags = {flags:#x} CodeExt = {more:#x} Code = {code:#x} \
             ID = {id}{extended} DLC = 0 Position = 0 Length = 0\r\n"
        );
    }
    let way = if row.rx { "Rx" } else { "Tx" };
    let name = format!("{id:X}{extended}");
    let (length, bits) = (row.length_ns, row.length_bits);
    if row.fd {
        let (brs, esi) = (u8::from(row.brs), u8::from(row.esi));
        let flags = 1 << 12 | u16::from(brs) << 13 | u16::from(esi) << 14;
        let (dlc, size) = (dlc_of(row.dlc), row.data.len());
        write!(out, "CANFD {channel:>3} {way} {name:>8}  {brs} {esi} {dlc:x} {size} ")?;
        asc_data(out, row.data)?;
        let (timing, data_timing) = (row.timing, row.data_timing);
        write!(out, " {length:>8} {bits:>4} {flags:x} 0 {timing:x} {data_timing:x} 0 0")?;
    } else {
        let kind = if row.remote { 'r' } else { 'd' };
        write!(out, "{channel}  {name:<15} {way}   {kind} {:x}", row.dlc)?;
        if !row.data.is_empty() && !row.remote {
            out.write_all(b" ")?;
            asc_data(out, row.data)?;
        }
        if length != 0 {
            write!(out, "  Length = {length} BitCount = {bits} ID = {id}{extended}")?;
        }
    }
    out.write_all(b"\r\n")
}

/// `00 1F FF`
fn asc_data(out: &mut impl Write, data: &[u8]) -> Result<()> {
    const DIGITS: &[u8; 16] = b"0123456789ABCDEF";
    for (i, x) in data.iter().enumerate() {
        let text = [b' ', DIGITS[usize::from(x >> 4)], DIGITS[usize::from(x & 15)]];
        out.write_all(&text[usize::from(i == 0)..])?;
    }
    Ok(())
}

// BLF

fn impossible(what: &str) -> Error {
    Error::new(ErrorKind::InvalidData, format!("A BLF file cannot have {what}"))
}

/// As python-can does it
const CONTAINER: usize = 128 << 10;

#[derive(Default)]
pub struct Blf {
    /// Objects that are not in a container yet
    waiting: Vec<u8>,
    objects: u32,
    unpacked: u64,
    last_ns: u64,
}

impl Blf {
    fn frame(&mut self, file: &mut impl Write, row: &Row) -> Result<()> {
        const EXTENDED: u32 = 0x8000_0000;
        let wrong = |what: &str| impossible(&format!("this {what}"));
        let id = u32::try_from(row.can_id).map_err(|_| wrong("identifier"))?
            | if row.extended { EXTENDED } else { 0 };
        let channel = u16::try_from(row.channel).map_err(|_| wrong("channel"))?.to_le_bytes();
        let dlc = u8::try_from(row.dlc).map_err(|_| wrong("DLC"));
        let sent = u8::from(!row.rx);

        let mut eight = [0; 8];
        let size = row.data.len().min(8);
        eight[..size].copy_from_slice(&row.data[..size]);

        if row.error {
            let (flags, code, more) = registers(row);
            let mut content = [0; 32];
            content[..2].copy_from_slice(&channel);
            content[4] = flags;
            content[8] = code;
            content[10] = row.dlc.min(8) as u8;
            content[16..20].copy_from_slice(&id.to_le_bytes());
            content[20..22].copy_from_slice(&more.to_le_bytes());
            content[24..].copy_from_slice(&eight);
            return self.add(file, 73, &[&content], row.t_ns);
        }
        if row.fd || row.timing != 0 || row.data_timing != 0 {
            let flags = u32::from(row.remote) << 4
                | u32::from(row.fd) << 12
                | u32::from(row.brs) << 13
                | u32::from(row.esi) << 14;
            let mut content = [0; 40];
            content[0] = u8::try_from(row.channel).map_err(|_| wrong("channel"))?;
            content[1] = dlc_of(row.dlc);
            content[2] = u8::try_from(row.data.len()).map_err(|_| wrong("number of bytes"))?;
            content[4..8].copy_from_slice(&id.to_le_bytes());
            content[8..12].copy_from_slice(&row.length_ns.to_le_bytes());
            content[12..16].copy_from_slice(&flags.to_le_bytes());
            content[16..20].copy_from_slice(&row.timing.to_le_bytes());
            content[20..24].copy_from_slice(&row.data_timing.to_le_bytes());
            content[32..34].copy_from_slice(&row.length_bits.to_le_bytes());
            content[34] = sent;
            return self.add(file, 101, &[&content, row.data], row.t_ns);
        }
        let mut content = [0; 24];
        content[..2].copy_from_slice(&channel);
        content[2] = sent | u8::from(row.remote) << 7;
        content[3] = dlc?;
        content[4..8].copy_from_slice(&id.to_le_bytes());
        content[8..16].copy_from_slice(&eight);
        if row.length_ns == 0 {
            return self.add(file, 1, &[&content[..16]], row.t_ns);
        }
        content[16..20].copy_from_slice(&row.length_ns.to_le_bytes());
        content[20] = row.length_bits.min(255) as u8;
        self.add(file, 86, &[&content], row.t_ns)
    }

    fn add(
        &mut self,
        file: &mut impl Write,
        kind: u32,
        content: &[&[u8]],
        t_ns: i64,
    ) -> Result<()> {
        const HEADER: usize = 32;
        const NANOSECONDS: u32 = 2;
        let t = u64::try_from(t_ns).map_err(|_| impossible("a time before its start"))?;
        let size = HEADER + content.iter().map(|x| x.len()).sum::<usize>();
        let out = &mut self.waiting;
        out.extend(b"LOBJ");
        out.extend((HEADER as u16).to_le_bytes());
        out.extend(1u16.to_le_bytes()); // version of the header
        out.extend((size as u32).to_le_bytes());
        out.extend(kind.to_le_bytes());
        out.extend(NANOSECONDS.to_le_bytes());
        out.extend([0; 4]);
        out.extend(t.to_le_bytes());
        content.iter().for_each(|x| out.extend(*x));
        out.resize(out.len() + size % 4, 0);
        self.objects += 1;
        self.last_ns = self.last_ns.max(t);
        while self.waiting.len() >= CONTAINER {
            self.pack(file)?;
        }
        Ok(())
    }

    /// Writes one container, if there is something for it.
    fn pack(&mut self, file: &mut impl Write) -> Result<()> {
        const HEADER: usize = 32;
        const LOG_CONTAINER: u32 = 10;
        const ZLIB: u16 = 2;
        let content = &self.waiting[..self.waiting.len().min(CONTAINER)];
        if content.is_empty() {
            return Ok(());
        }
        let packed = zlib(content)?;
        let size = HEADER + packed.len();
        let mut header = [0; HEADER];
        header[..4].copy_from_slice(b"LOBJ");
        header[4] = 16; // size of the first part of the header
        header[6] = 1;
        header[8..12].copy_from_slice(&(size as u32).to_le_bytes());
        header[12..16].copy_from_slice(&LOG_CONTAINER.to_le_bytes());
        header[16..18].copy_from_slice(&ZLIB.to_le_bytes());
        header[24..28].copy_from_slice(&(content.len() as u32).to_le_bytes());
        for part in [&header[..], &packed, &[0; 4][..size % 4]] {
            file.write_all(part)?;
        }
        self.unpacked += (HEADER + content.len()) as u64;
        self.waiting.drain(..self.waiting.len().min(CONTAINER));
        Ok(())
    }
}

fn zlib(content: &[u8]) -> Result<Vec<u8>> {
    let mut packed = Vec::with_capacity(content.len() / 2 + 64);
    let mut zlib = Compress::new(Compression::default(), true);
    loop {
        let rest = &content[zlib.total_in() as usize..];
        match zlib.compress_vec(rest, &mut packed, FlushCompress::Finish) {
            Ok(Status::StreamEnd) => return Ok(packed),
            Ok(_) => packed.reserve(content.len() / 2 + 64),
            Err(e) => return Err(e.into()),
        }
    }
}
