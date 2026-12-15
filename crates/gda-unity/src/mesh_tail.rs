use anyhow::{ensure, Context, Result};
pub struct Tail<'a> {
    pub packed_counts: [u32; 10],
    pub offset: u32,
    pub size: u32,
    pub path: &'a str,
}
pub fn parse(raw: &[u8], start: usize) -> Result<Tail<'_>> {
    struct R<'a> {
        b: &'a [u8],
        p: usize,
    }
    impl<'a> R<'a> {
        fn take(&mut self, n: usize) -> Result<&'a [u8]> {
            let end = self.p.checked_add(n).context("tail range overflow")?;
            let b = self.b.get(self.p..end).context("truncated mesh tail")?;
            self.p = end;
            Ok(b)
        }
        fn u32(&mut self) -> Result<u32> {
            Ok(u32::from_le_bytes(self.take(4)?.try_into()?))
        }
        fn align(&mut self) -> Result<()> {
            let n = (4 - self.p % 4) % 4;
            self.take(n)?;
            Ok(())
        }
        fn array(&mut self) -> Result<&'a [u8]> {
            let n = self.u32()? as usize;
            ensure!(n <= 256 * 1024 * 1024, "array cap");
            let b = self.take(n)?;
            self.align()?;
            Ok(b)
        }
    }
    let mut r = R { b: raw, p: start };
    let mut counts = [0; 10];
    for (i, c) in counts.iter_mut().enumerate() {
        *c = r.u32()?;
        if matches!(i, 0 | 1 | 2 | 3 | 7) {
            r.take(8)?;
        }
        r.array()?;
        let bits = r.take(1)?[0];
        ensure!(bits <= 32, "invalid packed bit size");
        r.align()?;
    }
    r.take(4 + 24 + 4)?;
    r.array()?;
    r.array()?;
    r.take(8)?;
    let offset = r.u32()?;
    let size = r.u32()?;
    let path = std::str::from_utf8(r.array()?)?;
    ensure!(r.p == raw.len(), "unconsumed mesh tail");
    ensure!(size == 0 || !path.is_empty(), "missing stream path");
    Ok(Tail {
        packed_counts: counts,
        offset,
        size,
        path,
    })
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn empty_tail() {
        let mut b = vec![];
        for i in 0..10 {
            b.extend([0; 4]);
            if matches!(i, 0 | 1 | 2 | 3 | 7) {
                b.extend([0; 8]);
            }
            b.extend([0; 8]);
        }
        b.extend([0; 32 + 8 + 8 + 12]);
        let t = parse(&b, 0).unwrap();
        assert_eq!(t.size, 0);
        assert!(parse(&b[..b.len() - 1], 0).is_err());
    }
}
