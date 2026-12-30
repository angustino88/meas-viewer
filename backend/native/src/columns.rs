//! Rows of frames, collected by column.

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
    pub t_ns: Vec<u8>,
    pub channel: Vec<u8>,
    pub can_id: Vec<u8>,
    pub extended: Vec<u8>,
    pub fd: Vec<u8>,
    pub brs: Vec<u8>,
    pub esi: Vec<u8>,
    pub remote: Vec<u8>,
    pub error: Vec<u8>,
    pub rx: Vec<u8>,
    pub dlc: Vec<u8>,
    /// Where the data of each row begins in `data`, and at last where it ends
    pub offsets: Vec<u8>,
    pub data: Vec<u8>,
    pub error_type: Vec<u8>,
    pub error_place: Vec<u8>,
    pub length_ns: Vec<u8>,
    pub length_bits: Vec<u8>,
    pub timing: Vec<u8>,
    pub data_timing: Vec<u8>,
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
