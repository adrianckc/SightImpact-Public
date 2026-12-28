// Copyright (c) 2026 Adrian Choy. Existing LICENSE/NOTICE applies.
// Experimental, local-only dependency-free optimizer; no integration with the app.
#![forbid(unsafe_op_in_unsafe_fn)]
use std::cmp::Reverse;
use std::panic::{catch_unwind, AssertUnwindSafe};

const MAX_MENUS: usize = 40;
const MAX_LEVELS: usize = 32;
const MAX_OPTIONS: usize = MAX_MENUS * MAX_LEVELS;
const MAX_PATHS: usize = 20_000;
const MAX_WORDS: usize = (MAX_PATHS + 63) / 64;
const MAX_COMBINATIONS: usize = 20_000;
const MAX_CHECKS: usize = 3_000_000;
const MAX_PACKET: usize = 64 * 1024 * 1024;

#[derive(Debug)]
struct Choice {
    cents: u64,
    blocked: Vec<u64>,
    churn: u32,
}

#[derive(Debug)]
struct Problem {
    menus: Vec<Vec<Choice>>,
    capabilities: Vec<Vec<(usize, u64)>>,
    critical: Vec<usize>,
    required: usize,
    words: usize,
    combinations: usize,
}

#[derive(Debug, Clone, PartialEq, Eq)]
struct Solution {
    indices: Vec<u32>,
    cents: u64,
    keep: usize,
    churn: u32,
    feasible: usize,
}

struct Reader<'a> { bytes: &'a [u8], offset: usize }
impl<'a> Reader<'a> {
    fn take(&mut self, count: usize) -> Option<&'a [u8]> {
        let end = self.offset.checked_add(count)?;
        let bytes = self.bytes.get(self.offset..end)?;
        self.offset = end;
        Some(bytes)
    }
    fn u32(&mut self) -> Option<u32> {
        Some(u32::from_le_bytes(self.take(4)?.try_into().ok()?))
    }
    fn u64(&mut self) -> Option<u64> {
        Some(u64::from_le_bytes(self.take(8)?.try_into().ok()?))
    }
}

fn parse(bytes: &[u8]) -> Option<Problem> {
    if bytes.len() > MAX_PACKET { return None; }
    let mut r = Reader { bytes, offset: 0 };
    if r.take(4)? != b"SI01" { return None; }
    let groups = r.u32()? as usize;
    let count = r.u32()? as usize;
    let caps = r.u32()? as usize;
    let words = r.u32()? as usize;
    let required = r.u32()? as usize;
    if !(1..=MAX_MENUS).contains(&groups) || !(1..=MAX_OPTIONS).contains(&count)
        || caps > MAX_PATHS || !(1..=MAX_WORDS).contains(&words) || required > caps {
        return None;
    }
    let expected = 24 + groups * 4 + count * 8 + count + count * words * 8
        + caps + caps * words * 8;
    if expected != bytes.len() { return None; }
    let lengths = (0..groups).map(|_| r.u32().map(|x| x as usize)).collect::<Option<Vec<_>>>()?;
    if lengths.iter().any(|&n| !(1..=MAX_LEVELS).contains(&n))
        || lengths.iter().sum::<usize>() != count { return None; }
    let combinations = lengths.iter().try_fold(1usize, |n, &m| n.checked_mul(m))?;
    if combinations > MAX_COMBINATIONS || combinations.checked_mul(caps.max(1))? > MAX_CHECKS {
        return None;
    }
    let prices = (0..count).map(|_| r.u64()).collect::<Option<Vec<_>>>()?;
    // Maximum possible total is checked before traversal, independently of feasibility.
    let mut start = 0;
    let mut max_sum = 0u64;
    for &len in &lengths {
        max_sum = max_sum.checked_add(*prices[start..start+len].iter().max()?)?;
        start += len;
    }
    let churns = r.take(count)?;
    if churns.iter().any(|&c| c > 1) { return None; }
    let mut menus = Vec::with_capacity(groups);
    let mut opt = 0;
    for len in lengths {
        let mut menu = Vec::with_capacity(len);
        for _ in 0..len {
            let blocked = (0..words).map(|_| r.u64()).collect::<Option<Vec<_>>>()?;
            if words == MAX_WORDS && blocked[words-1] >> (MAX_PATHS % 64) != 0 { return None; }
            menu.push(Choice { cents: prices[opt], blocked, churn: churns[opt] as u32 });
            opt += 1;
        }
        menus.push(menu);
    }
    let flags = r.take(caps)?;
    if flags.iter().any(|&c| c > 1) { return None; }
    let critical = flags.iter().enumerate().filter_map(|(i,&c)| if c == 1 { Some(i) } else { None }).collect();
    let mut capabilities = Vec::with_capacity(caps);
    for _ in 0..caps {
        // Sparse nonzero words avoid scanning the whole bit width for each pair.
        let mut mask = Vec::new();
        for i in 0..words {
            let v = r.u64()?;
            if words == MAX_WORDS && i == words-1 && v >> (MAX_PATHS % 64) != 0 { return None; }
            if v != 0 { mask.push((i,v)); }
        }
        capabilities.push(mask);
    }
    if r.offset != bytes.len() { return None; }
    Some(Problem { menus, capabilities, critical, required, words, combinations })
}

fn covered(mask: &[(usize,u64)], blocked: &[u64]) -> bool {
    mask.iter().any(|&(i,v)| (v & !blocked[i]) != 0)
}

struct Search<'a> {
    p: &'a Problem,
    order: Vec<u32>,
    best: Option<Solution>,
    feasible: usize,
}
impl Search<'_> {
    fn visit(&mut self, depth: usize, blocked: &[u64], cents: u64, churn: u32) {
        let p = self.p;
        // Blocking paths is monotone: remaining options cannot restore critical
        // coverage to an already-invalid prefix.
        if p.critical.iter().any(|&i| !covered(&p.capabilities[i], blocked)) { return; }
        if depth == p.menus.len() {
            let keep = p.capabilities.iter().filter(|m| covered(m, blocked)).count();
            if keep < p.required { return; }
            self.feasible += 1;
            let key = (cents, Reverse(keep), churn);
            if self.best.as_ref().map_or(true, |b| key < (b.cents, Reverse(b.keep), b.churn)) {
                // Strict key comparison preserves first option-order result on ties.
                self.best = Some(Solution { indices: self.order.clone(), cents, keep, churn, feasible: 0 });
            }
            return;
        }
        let mut next = vec![0; p.words];
        for (i, choice) in p.menus[depth].iter().enumerate() {
            self.order[depth] = i as u32;
            for (out, (&a, &b)) in next.iter_mut().zip(blocked.iter().zip(&choice.blocked)) {
                *out = a | b;
            }
            // parse proved sum of per-menu max prices fits u64; churn <= 40.
            self.visit(depth+1, &next, cents+choice.cents, churn+choice.churn);
        }
    }
}

fn solve(p: &Problem) -> Option<Solution> {
    let mut search = Search {
        p, order: vec![0;p.menus.len()], best: None, feasible: 0,
    };
    search.visit(0, &vec![0;p.words], 0, 0);
    let mut best = search.best?;
    best.feasible = search.feasible;
    Some(best)
}

fn execute(packet: &[u8]) -> Result<Vec<u8>, i32> {
    let p = parse(packet).ok_or(2)?;
    let b = solve(&p).ok_or(3)?;
    let mut out = Vec::with_capacity(32 + 4*b.indices.len());
    out.extend_from_slice(b"SO01");
    out.extend_from_slice(&(p.combinations as u32).to_le_bytes());
    out.extend_from_slice(&(b.feasible as u32).to_le_bytes());
    out.extend_from_slice(&(b.indices.len() as u32).to_le_bytes());
    out.extend_from_slice(&b.cents.to_le_bytes());
    out.extend_from_slice(&(b.keep as u32).to_le_bytes());
    out.extend_from_slice(&b.churn.to_le_bytes());
    for i in b.indices { out.extend_from_slice(&i.to_le_bytes()); }
    Ok(out)
}

/// Local in-process C ABI. Return 0 success, 1 invalid buffer, 2 invalid packet
/// (including limits/overflow), 3 no feasible combination, 4 caught panic.
/// No output bytes are written on failure.
///
/// # Safety
/// Caller must provide non-null, valid, non-overlapping buffers of the given
/// byte lengths for the duration of this call; input is read-only and output
/// is writable. ctypes wrapper owns both buffers. No raw addresses in packet.
/// Invalid addresses are outside this contract and not made safe by length checks.
#[no_mangle]
pub unsafe extern "C" fn sight_search(input: *const u8, len: usize,
                                       output: *mut u8, out_len: usize) -> i32 {
    if input.is_null() || output.is_null() || len == 0 || len > MAX_PACKET
        || !(36..=32+4*MAX_MENUS).contains(&out_len) {
        return 1;
    }
    let i = input as usize;
    let o = output as usize;
    let (Some(i_end),Some(o_end)) = (i.checked_add(len),o.checked_add(out_len)) else { return 1; };
    if i < o_end && o < i_end { return 1; }
    match catch_unwind(AssertUnwindSafe(|| {
        // SAFETY: caller contract guarantees a valid immutable byte buffer.
        let packet = unsafe { std::slice::from_raw_parts(input, len) };
        let result = execute(packet)?;
        if result.len() != out_len { return Err(1); }
        // SAFETY: output is valid, non-overlapping; exact length checked above.
        unsafe { std::ptr::copy_nonoverlapping(result.as_ptr(), output, result.len()); }
        Ok(())
    })) {
        Ok(Ok(())) => 0,
        Ok(Err(code)) => code,
        Err(_) => 4,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn packet(lens: &[u32], costs: &[u64], churn: &[u8], blocked: &[u64],
              flags: &[u8], masks: &[u64], words:u32, required:u32) -> Vec<u8> {
        let mut bytes = b"SI01".to_vec();
        for val in [lens.len() as u32, costs.len() as u32, flags.len() as u32, words,required] {
            bytes.extend(val.to_le_bytes());
        }
        for v in lens { bytes.extend(v.to_le_bytes()); }
        for v in costs { bytes.extend(v.to_le_bytes()); }
        bytes.extend(churn);
        for v in blocked { bytes.extend(v.to_le_bytes()); }
        bytes.extend(flags);
        for v in masks { bytes.extend(v.to_le_bytes()); }
        bytes
    }
    #[test]
    fn high_words_critical_tie_and_first_order() {
        // Bit 130 is the sole critical path; second and third choices tie.
        let bytes = packet(&[3], &[0,3,3], &[0,1,1],
                           &[0,0,4,0,0,0,0,0,0], &[1], &[0,0,4],3,1);
        let p = parse(&bytes).unwrap();
        let s = solve(&p).unwrap();
        assert_eq!(s, Solution { indices: vec![1], cents:3, keep:1,churn:1,feasible:2 });
        let out = execute(&bytes).unwrap();
        assert_eq!(&out[..4],b"SO01");
        assert_eq!(out.len(),36);
    }
    #[test]
    fn coverage_then_churn_tiebreak() {
        let b=packet(&[4], &[2,2,2,2], &[0,1,0,0],
                     &[2,0,0,0], &[0,0], &[1,2],1,0);
        let s=solve(&parse(&b).unwrap()).unwrap();
        assert_eq!(s.indices,vec![2]); // better keep, then lower churn, first tie.
        assert_eq!(s.keep,2);
        assert_eq!(s.feasible,4);
    }
    #[test]
    fn empty_and_impossible() {
        let b=packet(&[2], &[5,1], &[0,1], &[0,0], &[],&[],1,0);
        assert_eq!(solve(&parse(&b).unwrap()).unwrap().indices,vec![1]);
        let b=packet(&[1], &[1], &[0], &[1], &[1],&[1],1,1);
        assert_eq!(execute(&b),Err(3));
    }
    #[test]
    fn malformed_and_overflow() {
        let mut b=packet(&[1,1], &[u64::MAX,1], &[0,0], &[0,0], &[],&[],1,0);
        assert_eq!(execute(&b),Err(2));
        b=packet(&[1], &[1], &[0], &[0], &[],&[],1,0);
        assert!(execute(&b).is_ok());
        b[0]=0; assert_eq!(execute(&b),Err(2));
        assert_eq!(execute(&b[..12]),Err(2));
        b=packet(&[1], &[1], &[2], &[0], &[],&[],1,0);
        assert_eq!(execute(&b),Err(2));
    }
    #[test]
    fn guard_combination_limit() {
        let b=packet(&[32,32,32], &[0;96], &[0;96], &[0;96],&[],&[],1,0);
        assert_eq!(execute(&b),Err(2));
    }
    #[test]
    fn ffi_invalid_buffer_no_write() {
        let b=packet(&[1], &[1], &[0], &[0], &[],&[],1,0);
        let mut out=[0xAA;40];
        let rc=unsafe{sight_search(b.as_ptr(),b.len(),out.as_mut_ptr(),out.len())};
        assert_eq!(rc,1); assert_eq!(out,[0xAA;40]);
        let rc=unsafe{sight_search(b.as_ptr(),b.len(),out.as_mut_ptr(),36)};
        assert_eq!(rc,0); assert_eq!(&out[..4],b"SO01");
    }
}
