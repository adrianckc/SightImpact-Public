# Optional native optimizer (v1.1.0)

Default: original Python search. The native path is opt-in only, built locally from reviewed source. No runtime network access, automatic builds or library downloads. Do not use arbitrary DLLs or writable/untrusted checkout locations. Use Rust 1.101.0 and the appropriate platform linker (Windows MSVC or Linux standard toolchain), plus Python 3.12 and the existing pinned requirements. MacOS is not an acceptance target.

From the repository root in a suitable Python environment:

    python -m pip install -r requirements.txt
    cd native_optimizer
    cargo +1.101.0 test --offline --locked
    cargo +1.101.0 build --release --offline --locked
    cd ..

Keep Cargo's default target location (native_optimizer/target/release). The app loads the platform-specific library from this exact directory only. Do not set CARGO_TARGET_DIR or use a symlink. The default Docker deployment deliberately does not include any native binary or compiler.

PowerShell:

    $env:SIGHTIMPACT_OPTIMIZER = "rust"
    python app.py "examples/01 Retire endpoint logs.json"
    python -m unittest -v
    python verify_native.py

Linux shell:

    export SIGHTIMPACT_OPTIMIZER=rust
    python app.py "examples/01 Retire endpoint logs.json"
    python -m unittest -v
    python verify_native.py

The same operator setting applies to the loopback API (python app.py). In native mode a missing/unloadable library fails explicitly; /health/ready becomes unavailable. Invalid modes are rejected, and native error responses are not silently rerun in Python. Roll back immediately by removing SIGHTIMPACT_OPTIMIZER or setting it to python and restarting the process. No input/API option can choose a native library path.

The release candidate keeps the original 20,000-combination and three-million capability-check limits; cost is integer HK cents, arbitrary-width masks bounded by validated dependencies, and option-order ties preserved. Native code is dependency-free Rust with a bounded binary C ABI; ctypes owns non-overlapping buffers and validates the selected output. A locally compiled native library runs with process privileges; do not expose raw FFI pointers to untrusted input.

See [experimental pre-release](https://github.com/adrianckc/SightImpact-Public/releases/tag/experiment-20261229-rust-optimizer) for the earlier synthetic Windows benchmark (not an unconditional speed claim or production validation). Actual release-gate CI checks Windows/Linux, default deployment, browser and independent parity.
