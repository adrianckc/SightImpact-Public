# SightImpact optimizer experiment (not a release)

Baseline: public adrianckc/SightImpact-Public commit 31e5133e6cc409e3577c23a357f2678a09e32480.
Published to the independent experiment/rust-optimizer branch only. Original engine, API, UI, licensing and main branch are unchanged. The manifest verifies 39 selected baseline files at the pinned commit; no real employer or SIEM data. Original LICENSE, NOTICE and THIRD_PARTY_NOTICES are included.

## Design
- Original Python remains authoritative for input validation, cost in HK cents, dependency reasons and report formatting.
- Experimental common preparation preserves source insertion order and original unique-menu semantics (including zero-sampling equivalence); path masks use arbitrary-width Python integers.
- Optimized Python uses prefix OR/cost/churn accumulation, bounded caches (4096 entries each), and monotone critical-coverage pruning. It visits every feasible leaf in original order, retaining exact feasible counts and strict (cents, -keep, churn) tie-breaking.
- Experimental Rust cdylib receives a bounded, dependency-free little-endian packet through a local ctypes C ABI (no subprocess launch); arbitrary-width masks are represented by up to 313 u64 words. Native code uses sparse nonzero words for capability checks. Full result selection and coverage/cost are validated in Python. Independent raw-rule brute-force checks verify exact optimum and feasible counts. No case identifiers, paths or network operations enter the ABI.
- Original limits remain: <=20,000 combinations, <=3 million capability checks, <=40 menus, max 32 options per menu, max 20,000 path bits, <=64 MiB native packet. Integer cost overflow is rejected; this does not reject any validated upstream price totals.
- Unsafe Rust limited to bounded C ABI buffer views/copy; caller must provide valid, non-overlapping buffers for duration of call. Do not expose it to untrusted pointers or treat it as a production security boundary.

## Verified on Windows on 2026-12-29 (HKT)
Rust/Cargo 1.101.0, MSVC x64, Windows 11 build 26300, Python 3.14.0, FastAPI/Pydantic pinned versions 0.128.8/2.12.5.
- 39 baseline Git blob hashes verified before and after tests.
- 6/6 Rust unit tests and optimized release build passed.
- All 32 upstream tests passed per backend (in-process search substituted; original CLI subprocess intentionally unchanged), including deployment/import, stage exchange and bilingual masked report tests. PDF check explicitly false; not production deployment.
- 117 complete report comparisons against original and direct independent decimal-price/raw-rule optimum, including 16 example floor variants, 100 seeded random payloads, explicit option-order tie. The raw independent oracle includes selected levels, covered baseline pairs, exact feasible count and cost. All four measured workloads were separately exhaustively checked against the uncached raw-rule oracle and full baseline output.
- 255 independent low-level kernel cases (fixed, seeded random, impossible, >64-bit and bit 19,999), seven invalid Problem cases; malformed packet (3) and wrong output buffer length (1) rejected. Rust unit tests also check overflow, limit and exact tie.
- No new dependencies installed. Linux/macOS native validation and memory not measured. No API network latency or real-world detection performance claims.

## Median full analyze call time (ms)
Nine alternating runs per backend; includes pydantic model validation, preparation, encoding/ctypes boundary, native work, result verification, original evaluate/report assembly. Identical outputs checked each iteration; independent raw oracle run outside timing.

| Synthetic workload | Combinations | Distinct union masks | Path bits | Feasible | Original Python | Cached Python | Rust DLL |
|---|---:|---:|---:|---:|---:|---:|---:|
| Small example | 72 | 24 | 19 | 34 | 0.325 | 0.238 | 0.221 |
| Dense cache-friendly | 20,000 | 1 | 384 | 20,000 | 188.407 | 7.859 | 5.632 |
| Sparse | 20,000 | 2 | 96 | 1 | 10.327 | 3.769 | 3.838 |
| Diverse | 20,000 | 13,851 | 334 | 17,266 | 236.888 | 130.687 | 8.127 |

Diverse masks give 29.1x versus original Python and 16.1x versus cached Python on this Windows host. Repeated masks show large Python cache gains too; Rust is only 1.4x faster than cached Python there. Sparse workload is essentially equal against cached Python, and small absolute savings are under 0.1 ms against original.

**Recommendation:** keep original production/public implementation unchanged. Consider a separately reviewed pure-Python optimization first for low-maintenance portability, and an opt-in Rust extension for high-combination, diverse-mask workloads if cross-platform builds, additional native boundary review, resource measurements and broader realistic tests justify it. No unconditional replacement, merge or default backend change is recommended.

## Reproduce
Use existing Rust/Cargo/linker and a Python environment with the repository's requirements.txt installed. From the repository root on this experiment branch (use a checkout retaining original Git blob bytes, e.g. core.autocrlf=false):
```powershell
cd experiments/rust-optimizer
cargo test --offline
cargo build --release --offline --locked
python validate.py --repo ../.. --rust-lib ./target/release/sightimpact_optimizer_prototype.dll --output new-results.json
```

For Linux/macOS, use the built dynamic library path (typically libsightimpact_optimizer_prototype.so or .dylib) and Python 3; these platforms have NOT been tested. Run with synthetic inputs only. Use a fresh output filename.

See final-results.json for raw nine-run samples, workload diversity, test scope and actual environment. No compiled binaries, caches or private files are included.
