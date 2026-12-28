"""Local opt-in optimizer. The authoritative Python search remains the default."""
import ctypes
from dataclasses import dataclass
from math import prod
from functools import lru_cache
import sys
from pathlib import Path
import struct
from typing import Callable

MAX_COMBINATIONS = 20_000
MAX_CHECKS = 3_000_000
MAX_MENUS = 40
MAX_LEVELS = 32
MAX_PATHS = 20_000
MAX_WORDS = (MAX_PATHS + 63) // 64
MAX_PACKET = 64 * 1024 * 1024
CAP_ERROR = "Narrow the option sets. Maximum 20,000 combinations and 3 million capability checks."
NO_RESULT = "Baseline must be feasible"


@dataclass(frozen=True)
class Problem:
    choices: tuple
    masks: tuple
    critical_flags: tuple
    required: int

    @property
    def size(self):
        return prod(map(len, self.choices))


@dataclass(frozen=True)
class Result:
    selected: tuple
    cents: int
    keep: int
    churn: int
    feasible: int


def prepare(engine, c, sources, baseline, proposed, existing, critical, required):
    """Same insertion order, de-duplication, cost, and reasons as upstream search."""
    menus = {}
    for k in sources:
        unique = {}
        for level in [baseline[k], proposed[k], *c.menu.get(k, [])]:
            unique.setdefault((level.sample, level.days if level.sample else 0), level)
        menus[k] = list(unique.values())
    size = prod(map(len, menus.values()))
    if size > MAX_COMBINATIONS or size * max(1, len(existing)) > MAX_CHECKS:
        raise ValueError(CAP_ERROR)
    blocked_paths = {k: [0] * len(opts) for k, opts in menus.items()}
    masks = {pair: 0 for pair in existing}
    flag = 1
    for rule in c.rules:
        for asset in rule.assets:
            for path in rule.paths:
                pairs = [(asset, t) for t in rule.techniques if (asset, t) in existing]
                if not pairs:
                    continue
                for pair in pairs:
                    masks[pair] |= flag
                for need in path:
                    for j, level in enumerate(menus[need.source]):
                        if engine.reasons(sources[need.source], need, level, asset):
                            blocked_paths[need.source][j] |= flag
                flag <<= 1
    # Churn is constant per menu option; hoist comparison out of the loop.
    choices = tuple(
        tuple((engine.cost(sources[k], level), blocked_paths[k][i],
               int(baseline[k] != level)) for i, level in enumerate(menu))
        for k, menu in menus.items()
    )
    problem = Problem(choices, tuple(masks.values()),
                      tuple(k[0] in critical for k in masks), required)
    return menus, problem


def dimensions(p):
    """Bounds are same or more defensive than limits on validated upstream cases."""
    if not 1 <= len(p.choices) <= MAX_MENUS:
        raise ValueError("Invalid optimizer dimensions")
    if any(not 1 <= len(x) <= MAX_LEVELS for x in p.choices):
        raise ValueError("Invalid optimizer dimensions")
    size = p.size
    if size > MAX_COMBINATIONS or size * max(1, len(p.masks)) > MAX_CHECKS:
        raise ValueError(CAP_ERROR)
    if len(p.critical_flags) != len(p.masks) or not 0 <= p.required <= len(p.masks):
        raise ValueError("Invalid optimizer coverage")
    if any(type(flag) is not bool for flag in p.critical_flags):
        raise ValueError("Invalid optimizer critical flag")
    if any(type(x) is not int or x < 0 or x.bit_length() > MAX_PATHS for x in p.masks):
        raise ValueError("Invalid optimizer capability mask")
    for menu in p.choices:
        for price, mask, churn in menu:
            if (type(price) is not int or not 0 <= price < 2**64
                    or type(mask) is not int or mask < 0 or mask.bit_length() > MAX_PATHS
                    or type(churn) is not int or churn not in (0, 1)):
                raise ValueError("Invalid optimizer menu option")
    # Exact Python integers are preserved for all upstream costs; reject overflow
    # at native boundary even if a particular overflowing option would be infeasible.
    if sum(max(row[0] for row in menu) for menu in p.choices) >= 2**64:
        raise ValueError("Optimizer cost overflow")
    return size


def python_prefix(p):
    """Depth-first incremental OR/price/churn; bounded cache and critical-cut pruning.

    Prefix traversal still visits feasible leaves in original product order.
    A blocked critical path can never become unblocked by a later OR, so pruning
    a critical-invalid prefix does not drop any feasible combination.
    """
    dimensions(p)
    masks = p.masks
    must = [m for m, crit in zip(masks, p.critical_flags) if crit]
    order = [0] * len(p.choices)
    best = None
    feasible = 0
    # Bound cache growth explicitly; repeated blocked unions share coverage.
    # This changes neither feasible leaf enumeration nor first-order tie selection.
    critical_cache = {}
    keep_cache = {}
    cache_limit = 4096

    def visit(depth, blocked, cents, churn):
        nonlocal best, feasible
        allowed = critical_cache.get(blocked)
        if allowed is None:
            unblocked = ~blocked
            allowed = all(mask & unblocked for mask in must)
            if len(critical_cache) < cache_limit:
                critical_cache[blocked] = allowed
        if not allowed:
            return
        if depth == len(p.choices):
            keep = keep_cache.get(blocked)
            if keep is None:
                unblocked = ~blocked
                keep = sum(bool(mask & unblocked) for mask in masks)
                if len(keep_cache) < cache_limit:
                    keep_cache[blocked] = keep
            if keep < p.required:
                return
            feasible += 1
            key = (cents, -keep, churn)
            if best is None or key < best[0]:
                best = key, tuple(order)
            return
        for i, (price, failed, change) in enumerate(p.choices[depth]):
            order[depth] = i
            visit(depth + 1, blocked | failed, cents + price, churn + change)

    visit(0, 0, 0, 0)
    if best is None:
        raise ValueError(NO_RESULT)
    key, selected = best
    return Result(selected, key[0], -key[1], key[2], feasible)


def pack_problem(p):
    """Length-delimited little-endian packet; no strings, identifiers, or pointers."""
    size = dimensions(p)
    rows = tuple(row for menu in p.choices for row in menu)
    bits = max([m.bit_length() for m in p.masks] +
               [row[1].bit_length() for row in rows] + [1])
    words = (bits + 63) // 64
    if words > MAX_WORDS:
        raise ValueError("Invalid optimizer path width")
    width = words * 8
    header = struct.pack("<4s5I", b"SI01", len(p.choices), len(rows),
                         len(p.masks), words, p.required)
    packet = b"".join((
        header,
        struct.pack(f"<{len(p.choices)}I", *map(len, p.choices)),
        struct.pack(f"<{len(rows)}Q", *(row[0] for row in rows)),
        bytes(row[2] for row in rows),
        b"".join(row[1].to_bytes(width, "little") for row in rows),
        bytes(p.critical_flags),
        b"".join(m.to_bytes(width, "little") for m in p.masks),
    ))
    if len(packet) > MAX_PACKET:
        raise ValueError("Optimizer packet too large")
    return packet, size


class Native:
    """Load a built local library once; each call includes encoding and validation."""
    def __init__(self, dll):
        library = Path(dll).resolve(strict=True)
        if not library.is_file():
            raise ValueError("Native optimizer library is not a regular file")
        # On Windows, do not search CWD/PATH for dependent DLLs.
        if sys.platform == "win32":
            self.dll = ctypes.CDLL(str(library), winmode=0x00000100 | 0x00001000)
        else:
            self.dll = ctypes.CDLL(str(library))
        self.call = self.dll.sight_search
        self.call.argtypes = [ctypes.c_void_p, ctypes.c_size_t,
                              ctypes.c_void_p, ctypes.c_size_t]
        self.call.restype = ctypes.c_int

    def raw(self, packet, output_size):
        if not isinstance(packet, bytes) or not 0 < len(packet) <= MAX_PACKET:
            raise ValueError("Invalid native optimizer input length")
        if type(output_size) is not int or not 1 <= output_size <= 32 + 4 * MAX_MENUS:
            raise ValueError("Invalid native optimizer output length")
        # Both buffers are owned by this call, non-overlapping, and exactly sized.
        inp = ctypes.create_string_buffer(packet, len(packet))
        out = ctypes.create_string_buffer(output_size)
        rc = self.call(inp, len(packet), out, output_size)
        return rc, out.raw

    def solve(self, p):
        packet, size = pack_problem(p)
        groups = len(p.choices)
        rc, out = self.raw(packet, 32 + 4 * groups)
        if rc != 0:
            raise ValueError(NO_RESULT if rc == 3 else f"Native optimizer error {rc}")
        magic, combinations, feasible, count, cents, keep, churn = struct.unpack_from(
            "<4sIIIQII", out)
        if (magic != b"SO01" or combinations != size or count != groups or
                not 1 <= feasible <= size or keep > len(p.masks) or churn > groups):
            raise ValueError("Invalid native optimizer response")
        selected = struct.unpack_from(f"<{groups}I", out, 32)
        if any(i >= len(menu) for i, menu in zip(selected, p.choices)):
            raise ValueError("Invalid native optimizer selection")
        # Independently validate the returned chosen combination (not just rc).
        total = blocked = changed = 0
        for menu, i in zip(p.choices, selected):
            price, mask, shift = menu[i]
            total += price
            blocked |= mask
            changed += shift
        covered = tuple(bool(mask & ~blocked) for mask in p.masks)
        if ((total, sum(covered), changed) != (cents, keep, churn)
                or keep < p.required
                or any(flag and not ok for flag, ok in zip(p.critical_flags, covered))):
            raise ValueError("Native returned inconsistent coverage/cost")
        return Result(selected, cents, keep, churn, feasible)


def make_search(engine, solver: Callable[[Problem], Result]):
    def search(c, sources, baseline, proposed, existing, critical, required):
        menus, p = prepare(engine, c, sources, baseline, proposed, existing, critical, required)
        result = solver(p)
        return ({k: options[i] for (k, options), i in zip(menus.items(), result.selected)},
                dict(combinations=p.size, feasible=result.feasible, required=required))
    return search


@lru_cache(maxsize=1)
def configured_native():
    """Only load the locally built, fixed-location library. Never build/download on demand."""
    name = {"win32": "sightimpact_optimizer_prototype.dll",
            "linux": "libsightimpact_optimizer_prototype.so",
            "darwin": "libsightimpact_optimizer_prototype.dylib"}.get(sys.platform)
    if name is None:
        raise ValueError("Native optimizer unavailable on this platform; use python")
    directory = Path(__file__).resolve().parent / "native_optimizer" / "target" / "release"
    library = directory / name
    try:
        # Reject a redirected build directory or library symlink. The user must trust
        # the checked-out source and compiler; this is not an untrusted plugin loader.
        if directory.resolve(strict=True) != directory or library.is_symlink():
            raise ValueError("Redirected native library")
        return Native(library)
    except (OSError, ValueError, AttributeError):
        raise ValueError("Native optimizer unavailable; build the local library or set SIGHTIMPACT_OPTIMIZER=python") from None
