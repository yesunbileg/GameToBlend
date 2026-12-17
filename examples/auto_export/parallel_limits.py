"""Linux process/resource guards for this private, bounded Blender batch."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import threading
import time

MIB = 1 << 20
PACKET_BYTES = 64 * MIB
CHILD_FILE_BYTES = 64 * MIB
CHILD_VIRTUAL_BYTES = 4096 * MIB
CHILD_RSS_BYTES = 1280 * MIB
AGGREGATE_RSS_BYTES = 5120 * MIB
RSS_POLL_SECONDS = 0.05
NATIVE_AND_HOST_RESERVE_MIB = 2048
FROZEN_HOST_RESERVE_MIB = 1024
SLOT_RESERVE_MIB = 768
BASE_DISK_RESERVE_BYTES = 512 * MIB

def minimum_export_disk_bytes():
    """The existing native-plus-one-Blender floor, before any census writes."""
    return BASE_DISK_RESERVE_BYTES + PACKET_BYTES + CHILD_FILE_BYTES



def _kib(path, key):
    """Read one numeric Linux memory field; a short-lived child may be gone."""
    try:
        for line in Path(path).read_text().splitlines():
            if line.startswith(key + ":"):
                return int(line.split()[1])
    except (OSError, ValueError, IndexError):
        return None
    return None


def allocation(requested):
    """Production: admit only when there is room for the resident native index."""
    return _allocation(requested, NATIVE_AND_HOST_RESERVE_MIB)


def frozen_packet_allocation(requested):
    """Packet-only benchmark after the native process exited. Never for export."""
    return _allocation(requested, FROZEN_HOST_RESERVE_MIB)


def _allocation(requested, reserve_mib):
    """Admission bound; actual sampled RSS limits remain active during the run."""
    if type(requested) is not int or not 1 <= requested <= 4:
        raise ValueError("expected one to four Blender workers")
    available = _kib("/proc/meminfo", "MemAvailable")
    if available is None:
        raise OSError("Linux available RAM could not be observed")
    affinity = len(os.sched_getaffinity(0))
    capacity = (available // 1024 - reserve_mib) // SLOT_RESERVE_MIB
    effective = min(requested, affinity, capacity)
    if effective < 1:
        raise OSError("insufficient observed RAM for native index plus Blender")
    # Each accepted packet and child output occupy a distinct local staging slot.
    return dict(
        workers_requested=requested, workers_effective=effective,
        threads_per_child=1, affinity_cpus=affinity, available_mib_at_start=available // 1024,
        disk_reserve_bytes=BASE_DISK_RESERVE_BYTES + effective * (PACKET_BYTES + CHILD_FILE_BYTES),
        max_packet_bytes=PACKET_BYTES, blender_as_limit_bytes=CHILD_VIRTUAL_BYTES,
        blender_file_limit_bytes=CHILD_FILE_BYTES, sampled_child_rss_limit_bytes=CHILD_RSS_BYTES,
        sampled_aggregate_rss_limit_bytes=min(AGGREGATE_RSS_BYTES, (available - 512 * 1024) * 1024),
        rss_poll_interval_ms=int(RSS_POLL_SECONDS * 1000),
    )


def bounded_command(argv):
    wrapper = shutil.which("prlimit")
    if wrapper is None:
        raise OSError("Linux prlimit is required for Blender child caps")
    return [wrapper, f"--as={CHILD_VIRTUAL_BYTES}:{CHILD_VIRTUAL_BYTES}",
            f"--fsize={CHILD_FILE_BYTES}:{CHILD_FILE_BYTES}", "--", *argv]


class Audit:
    """Record real Popen/wait pairs, and limit sampled RSS of our own children."""

    def __init__(self, stream, config):
        self.stream = stream
        self.config = config
        self.start_ns = time.monotonic_ns()
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.active = {}
        self.killed = set()
        self.native_pid = None
        self.indexes = 0
        self.peak_children = 0
        self.peak_pending = 0
        self.sampled_peak_live = 0
        self.samples_with_overlap = 0
        self.peak_rss = 0
        self.rss_samples = 0
        self.blender_start_ns = None
        self.blender_end_ns = None
        self.thread = threading.Thread(target=self._sample_loop, name="GDATB RAM guard", daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.stop.set()
        self.thread.join()

    def _event(self, event, **fields):
        at = time.monotonic_ns() - self.start_ns
        self.stream.write(json.dumps(dict(event=event, time_ns=at, **fields),
                                     sort_keys=True, allow_nan=False).encode()+b"\n")
        self.stream.flush()
        return at

    def native_start(self, worker):
        with self.lock:
            self.native_pid = getattr(getattr(worker, "process", None), "pid", None)
            self._event("INDEX_START", pid=self.native_pid)

    def native_ready(self, state):
        with self.lock:
            self.indexes += 1
            self._event("INDEX_READY", pid=self.native_pid, build=state["build"],
                        verified_sources=state["verified_sources"])

    def native_end(self):
        with self.lock:
            self._event("INDEX_END", pid=self.native_pid)
            self.native_pid = None

    def pending(self, count):
        with self.lock:
            self.peak_pending = max(self.peak_pending, count)

    def observer(self, ordinal):
        @contextmanager
        def observe(script, proc):
            stage = script[0] if isinstance(script, (list, tuple)) else script
            with self.lock:
                self.active[proc] = (ordinal, stage)
                self.peak_children = max(self.peak_children, len(self.active))
                at = self._event("BLENDER_START", pid=proc.pid, ordinal=ordinal, stage=stage, threads=1)
                if self.blender_start_ns is None:
                    self.blender_start_ns = at
            try:
                yield
            finally:
                with self.lock:
                    del self.active[proc]
                    self.blender_end_ns = self._event(
                        "BLENDER_END", pid=proc.pid, ordinal=ordinal, stage=stage, returncode=proc.returncode)
        return observe

    @staticmethod
    def _rss(pid):
        if pid is None:
            return 0
        return 1024 * (_kib(f"/proc/{pid}/status", "VmRSS") or 0)

    def _sample_loop(self):
        while not self.stop.wait(RSS_POLL_SECONDS):
            with self.lock:
                rows = [(self._rss(p.pid), p) for p in self.active if p.poll() is None]
                total = self._rss(self.native_pid) + self._rss(os.getpid()) + sum(n for n, _ in rows)
                self.rss_samples += 1
                self.sampled_peak_live = max(self.sampled_peak_live, len(rows))
                self.samples_with_overlap += int(len(rows) > 1)
                self.peak_rss = max(self.peak_rss, total)
                live = [(rss, p) for rss, p in rows if p not in self.killed]
                large = [(rss,p) for rss,p in live if rss > CHILD_RSS_BYTES]
                if not large and live and total > self.config["sampled_aggregate_rss_limit_bytes"]:
                    large = [max(live, key=lambda x: x[0])]
                for rss, p in large:
                    ordinal, stage = self.active[p]
                    self.killed.add(p)
                    self._event("RSS_CAP_KILL", pid=p.pid, ordinal=ordinal, stage=stage,
                                child_rss_bytes=rss, aggregate_rss_bytes=total)
                    p.kill()

    def summary(self):
        elapsed = ((self.blender_end_ns - self.blender_start_ns)/1e9
                   if self.blender_end_ns is not None else 0.0)
        return dict(self.config, verified_native_indexes=self.indexes,
                    peak_blender_children=self.peak_children,
                    peak_pending_items=self.peak_pending,
                    sampled_peak_live_blender_children=self.sampled_peak_live,
                    rss_samples_with_multiple_live=self.samples_with_overlap,
                    rss_samples=self.rss_samples, sampled_peak_rss_bytes=self.peak_rss,
                    observed_blender_window_seconds=round(elapsed,3),
                    resource_limit_kills=len(self.killed))


def live_slots(ceiling):
    """A long export can lose free RAM to tmpfs or unrelated host work."""
    free = _kib("/proc/meminfo", "MemAvailable")
    return max(0, min(ceiling, (free or 0) // (1024 * SLOT_RESERVE_MIB)))


def admit_disk(limits, free, *, native_rss_bytes=0):
    """Clamp after indexing. The accounting floor never bypasses a per-job guard."""
    if type(free) is not int or free < 0 or type(native_rss_bytes) is not int or native_rss_bytes < 0:
        raise ValueError("unavailable resource observation")
    per_slot = PACKET_BYTES + CHILD_FILE_BYTES
    capacity = max(1, (free - BASE_DISK_RESERVE_BYTES)//per_slot)
    reserve = max(NATIVE_AND_HOST_RESERVE_MIB, (native_rss_bytes + MIB - 1) // MIB)
    remaining = (limits["available_mib_at_start"] - reserve) // SLOT_RESERVE_MIB
    count = min(limits["workers_effective"], capacity, remaining)
    if count < 1:
        raise OSError("insufficient observed RAM after indexing")
    return dict(limits, disk_free_at_admission=free, workers_effective=count,
                native_rss_at_admission=native_rss_bytes,
                disk_reserve_bytes=BASE_DISK_RESERVE_BYTES + count * per_slot)
