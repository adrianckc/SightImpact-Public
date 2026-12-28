# Changelog

## 1.1.0

- Optional local Rust optimizer at the existing search boundary, with explicit operator opt-in.
- Existing Python implementation remains default; input schema, exact monetary arithmetic, ordering, limits and report schema preserved. Release metadata updated.
- No runtime downloads, compilation or native library dependency by default. Explicit native mode fails closed if its locally built library is unavailable.
- Default container remains Python-only. See [native optimizer guide](docs/NATIVE_OPTIMIZER.md) for source build, verification and rollback.

## 1.0.0

Initial public offline lab release. PDF previews and mobile screenshot are historical v1.0.0; HTML samples are updated to v1.1.0 and still checked byte-for-byte by regression tests.
