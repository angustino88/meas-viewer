//! Finds the time ranges in which signals have invalid values.
//!
//! The reference is `_Signal` in app/processing/checks.py, with `decode_matrix` of
//! app/decoders/bulk.py below it. Both have to give the same: tests/test_native.py compares them.
//! What is different there in rare cases, such as 16-bit floats, is not done here. See
//! app/processing/native_values.py.

use std::cmp::Reverse;

/// How many time ranges are listed for each signal: the longest ones. `KEEP` in scan.py
const KEEP: usize = 100;

// Index in `REASONS` of checks.py
const NAMED: u8 = 1;
const NOT_AVAILABLE: u8 = 2;
const ERROR: u8 = 3;
const RANGE: u8 = 4;
const NOT_A_NUMBER: u8 = 5;

#[derive(Clone, Copy, PartialEq)]
pub enum Kind {
    Unsigned,
    Signed,
    Float,
    Double,
}

/// Where a value is in a frame: in 8 bytes that follow each other
pub struct Bits {
    /// Of its lowest bit
    pub byte: usize,
    pub right: u32,
    pub big_endian: bool,
    /// A frame has the value when it is longer than this
    pub last: usize,
    pub kind: Kind,
    /// Number of bits
    pub length: u32,
}

/// Zeros before and behind each frame, so that 8 bytes can be read anywhere in it
const AROUND: usize = 8;

impl Bits {
    fn fits(&self, message: usize) -> bool {
        self.byte < message && self.length > 0 && self.right < 8 && self.right + self.length <= 64
    }

    /// `frame` has zeros from the end of its data on, and `AROUND` it.
    fn read(&self, frame: &[u8]) -> u64 {
        let word = |from: usize| *frame[from..].first_chunk().expect("It fits");
        let all = if self.big_endian {
            u64::from_be_bytes(word(AROUND + self.byte - 7))
        } else {
            u64::from_le_bytes(word(AROUND + self.byte))
        };
        let unused = 64 - self.length;
        let left = all << (unused - self.right);
        // This shift repeats the sign.
        if self.kind == Kind::Signed { (left as i64 >> unused) as u64 } else { left >> unused }
    }
}

/// A page of a multiplexer
pub struct Page {
    /// The page in which the multiplexer itself is. It comes before this one in the list.
    pub inside: Option<usize>,
    pub multiplexer: Bits,
    pub numbers: Vec<i64>,
}

pub enum Scaling {
    None,
    /// As whole numbers, without the rounding of a float
    Whole(i64, i64),
    Real(f64, f64),
}

pub struct Signal {
    pub bits: Bits,
    pub page: Option<usize>,
    pub scaling: Scaling,
    pub range: Option<(f64, f64)>,
    /// From here on, a value before scaling is "error" and "not available"
    pub reserved: Option<(u64, u64)>,
    /// Values before scaling that have a name, sorted, and whether it says that they are invalid
    pub names: Vec<(i64, bool)>,
}

impl Signal {
    fn scaled(&self, raw: u64) -> f64 {
        let value = match self.bits.kind {
            Kind::Float => f64::from(f32::from_bits(raw as u32)),
            Kind::Double => f64::from_bits(raw),
            Kind::Signed => raw as i64 as f64,
            Kind::Unsigned => raw as f64,
        };
        match self.scaling {
            Scaling::None => value,
            Scaling::Whole(scale, offset) => (raw as i64 * scale + offset) as f64,
            Scaling::Real(scale, offset) => value * scale + offset,
        }
    }

    /// 0: the value is right
    fn reason(&self, raw: u64, value: f64) -> u8 {
        if !self.names.is_empty() {
            let found = self.names.binary_search_by_key(&(raw as i64), |x| x.0);
            if let Ok(i) = found {
                return if self.names[i].1 { NAMED } else { 0 };
            }
        }
        match self.reserved {
            Some((_, missing)) if raw >= missing => return NOT_AVAILABLE,
            Some((error, _)) if raw >= error => return ERROR,
            _ => {}
        }
        if matches!(self.bits.kind, Kind::Float | Kind::Double) && !value.is_finite() {
            return NOT_A_NUMBER;
        }
        match self.range {
            Some((low, high)) if value < low || value > high => RANGE,
            _ => 0,
        }
    }
}

/// Length and start of a time range, its end, and the first value with the reason
pub type Range = (i64, i64, i64, f64, u8);

#[derive(Clone, Default)]
pub struct Found {
    pub frames: u64,
    pub bad: u64,
    /// Time of the last frame
    pub last: i64,
    /// Start, value and reason of a time range that has not ended yet
    pub open: Option<(i64, f64, u8)>,
    /// Number of time ranges that have ended
    pub count: u64,
    /// The longest of them. Of those with the same length, the earlier ones
    pub longest: Vec<Range>,
}

impl Found {
    fn add(&mut self, t: i64, value: f64, reason: u8) {
        self.frames += 1;
        self.last = t;
        if reason != 0 {
            self.bad += 1;
            self.open.get_or_insert((t, value, reason));
        } else if let Some((start, value, reason)) = self.open.take() {
            self.count += 1;
            self.keep((t - start, start, t, value, reason));
        }
    }

    fn keep(&mut self, range: Range) {
        if self.longest.len() == KEEP {
            if range.0 <= self.longest[KEEP - 1].0 {
                return;
            }
            self.longest.pop();
        }
        let place = self.longest.partition_point(|x| Reverse(x.0) <= Reverse(range.0));
        self.longest.insert(place, range);
    }
}

/// The signals of one message
pub struct Check {
    /// Bytes of the message
    length: usize,
    pages: Vec<Page>,
    signals: Vec<(Signal, Found)>,
    // Of the frame that is read now
    frame: Vec<u8>,
    there: Vec<bool>,
}

impl Check {
    /// None: a value is not inside of the message, or a page is not behind the one around it.
    pub fn new(length: usize, pages: Vec<Page>, signals: Vec<Signal>) -> Option<Self> {
        let fits = |x: &Bits| x.fits(length);
        let right = pages
            .iter()
            .enumerate()
            .all(|(i, x)| fits(&x.multiplexer) && x.inside.is_none_or(|above| above < i))
            && signals.iter().all(|x| fits(&x.bits) && x.page.is_none_or(|i| i < pages.len()));
        right.then(|| Self {
            length,
            there: vec![false; pages.len()],
            pages,
            signals: signals.into_iter().map(|x| (x, Found::default())).collect(),
            frame: vec![0; AROUND + length + AROUND],
        })
    }

    /// The next frame of the message, in the order of time
    pub fn add(&mut self, t: i64, data: &[u8]) {
        let size = data.len();
        let (there, missing) =
            self.frame[AROUND..][..self.length].split_at_mut(size.min(self.length));
        there.copy_from_slice(&data[..there.len()]);
        missing.fill(0);
        for (i, page) in self.pages.iter().enumerate() {
            self.there[i] = size > page.multiplexer.last
                && page.inside.is_none_or(|above| self.there[above])
                && page.numbers.contains(&(page.multiplexer.read(&self.frame) as i64));
        }
        for (signal, found) in &mut self.signals {
            if size > signal.bits.last && signal.page.is_none_or(|i| self.there[i]) {
                let raw = signal.bits.read(&self.frame);
                let value = signal.scaled(raw);
                found.add(t, value, signal.reason(raw, value));
            }
        }
    }

    pub fn found(&self) -> impl Iterator<Item = &Found> {
        self.signals.iter().map(|x| &x.1)
    }
}
