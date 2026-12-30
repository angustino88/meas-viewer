//! Rows of frames, by column.

/// Something that has frames, such as a file
pub trait Source: Send {
    /// Adds rows until there are `rows` or a few more. False: this was the end.
    /// After an error, the rows before the damaged place are there.
    fn read(&mut self, rows: usize, out: &mut Columns) -> Result<bool, String>;

    /// How many bytes were read
    fn position(&self) -> u64;
}

/// As NumPy rounds it
pub fn nanoseconds(seconds: f64) -> i64 {
    let t = (seconds * 1e9).round_ties_even();
    if t.abs() < i64::MAX as f64 { t as i64 } else { i64::MIN }
}

/// One row of `FRAME_SCHEMA` in app/parsers/can_log.py, without its number.
#[derive(Default)]
pub struct Row<'a> {
    pub t_ns: i64,
    pub channel: i16,
    pub can_id: i64,
    pub extended: bool,
    pub fd: bool,
    pub brs: bool,
    pub esi: bool,
    pub remote: bool,
    pub error: bool,
    pub rx: bool,
    pub dlc: u16,
    pub data: &'a [u8],
    /// Zeros behind the data, for bytes that the file does not have.
    pub padding: usize,
    pub error_type: u8,
    pub error_place: u8,
    pub length_ns: u32,
    pub length_bits: u16,
    pub timing: u32,
    pub data_timing: u32,
}

/// The content of the Arrow buffers. A bool is one byte here.
pub struct Columns {
    pub rows: usize,
    t_ns: Vec<u8>,
    channel: Vec<u8>,
    can_id: Vec<u8>,
    extended: Vec<u8>,
    fd: Vec<u8>,
    brs: Vec<u8>,
    esi: Vec<u8>,
    remote: Vec<u8>,
    error: Vec<u8>,
    rx: Vec<u8>,
    dlc: Vec<u8>,
    /// Where the data of each row begins in `data`, and at last where it ends
    offsets: Vec<u8>,
    data: Vec<u8>,
    error_type: Vec<u8>,
    error_place: Vec<u8>,
    length_ns: Vec<u8>,
    length_bits: Vec<u8>,
    timing: Vec<u8>,
    data_timing: Vec<u8>,
}

/// The offsets have 32 bits. One object of a file adds far less than what is left.
const MOST_BYTES: usize = 1 << 30;

impl Columns {
    pub fn new(rows: usize) -> Self {
        let rows = rows.min(1 << 20);
        let of = |bytes: usize| Vec::with_capacity(rows * bytes);
        let mut offsets = of(4);
        offsets.extend(0i32.to_le_bytes());
        Self {
            rows: 0,
            t_ns: of(8),
            channel: of(2),
            can_id: of(8),
            extended: of(1),
            fd: of(1),
            brs: of(1),
            esi: of(1),
            remote: of(1),
            error: of(1),
            rx: of(1),
            dlc: of(2),
            offsets,
            data: of(8),
            error_type: of(1),
            error_place: of(1),
            length_ns: of(4),
            length_bits: of(2),
            timing: of(4),
            data_timing: of(4),
        }
    }

    pub const COUNT: usize = 19;

    /// In the order of `FRAME_SCHEMA`. The offsets are in front of the data.
    pub fn all(&self) -> [&[u8]; Self::COUNT] {
        [
            &self.t_ns,
            &self.channel,
            &self.can_id,
            &self.extended,
            &self.fd,
            &self.brs,
            &self.esi,
            &self.remote,
            &self.error,
            &self.rx,
            &self.dlc,
            &self.offsets,
            &self.data,
            &self.error_type,
            &self.error_place,
            &self.length_ns,
            &self.length_bits,
            &self.timing,
            &self.data_timing,
        ]
    }

    pub fn is_full(&self, rows: usize) -> bool {
        self.rows >= rows || self.data.len() >= MOST_BYTES
    }

    pub fn push(&mut self, row: &Row) {
        self.rows += 1;
        self.t_ns.extend(row.t_ns.to_le_bytes());
        self.channel.extend(row.channel.to_le_bytes());
        self.can_id.extend(row.can_id.to_le_bytes());
        self.extended.push(row.extended.into());
        self.fd.push(row.fd.into());
        self.brs.push(row.brs.into());
        self.esi.push(row.esi.into());
        self.remote.push(row.remote.into());
        self.error.push(row.error.into());
        self.rx.push(row.rx.into());
        self.dlc.extend(row.dlc.to_le_bytes());
        self.data.extend(row.data);
        self.data.resize(self.data.len() + row.padding, 0);
        self.offsets.extend((self.data.len() as i32).to_le_bytes());
        self.error_type.push(row.error_type);
        self.error_place.push(row.error_place);
        self.length_ns.extend(row.length_ns.to_le_bytes());
        self.length_bits.extend(row.length_bits.to_le_bytes());
        self.timing.extend(row.timing.to_le_bytes());
        self.data_timing.extend(row.data_timing.to_le_bytes());
    }
}

/// The same columns, to read them again
pub struct Table<T> {
    pub rows: usize,
    columns: [T; Columns::COUNT],
}

impl<T: AsRef<[u8]>> Table<T> {
    /// In the order of `Columns::all`. None: they do not have so many rows.
    pub fn new(rows: usize, columns: Vec<T>) -> Option<Self> {
        const WIDTHS: [usize; Columns::COUNT] =
            [8, 2, 8, 1, 1, 1, 1, 1, 1, 1, 2, 4, 0, 1, 1, 4, 2, 4, 4];
        let columns: [T; Columns::COUNT] = columns.try_into().ok()?;
        let sizes = columns.iter().map(|x| x.as_ref().len());
        let fits = sizes.zip(WIDTHS).all(|(size, width)| size >= rows * width);
        fits.then_some(Self { rows, columns })
    }

    pub fn row(&self, i: usize) -> Option<Row<'_>> {
        let flag = |at: usize| self.columns[at].as_ref()[i] != 0;
        let place = |i| usize::try_from(i32::from_le_bytes(self.bytes(11, i)?)).ok();
        Some(Row {
            t_ns: i64::from_le_bytes(self.bytes(0, i)?),
            channel: i16::from_le_bytes(self.bytes(1, i)?),
            can_id: i64::from_le_bytes(self.bytes(2, i)?),
            extended: flag(3),
            fd: flag(4),
            brs: flag(5),
            esi: flag(6),
            remote: flag(7),
            error: flag(8),
            rx: flag(9),
            dlc: u16::from_le_bytes(self.bytes(10, i)?),
            data: self.columns[12].as_ref().get(place(i)?..place(i + 1)?)?,
            padding: 0,
            error_type: self.columns[13].as_ref()[i],
            error_place: self.columns[14].as_ref()[i],
            length_ns: u32::from_le_bytes(self.bytes(15, i)?),
            length_bits: u16::from_le_bytes(self.bytes(16, i)?),
            timing: u32::from_le_bytes(self.bytes(17, i)?),
            data_timing: u32::from_le_bytes(self.bytes(18, i)?),
        })
    }

    fn bytes<const N: usize>(&self, column: usize, i: usize) -> Option<[u8; N]> {
        self.columns[column].as_ref().get(i * N..(i + 1) * N)?.try_into().ok()
    }
}
