"""Real local telemetry and native Windows Recycle Bin operations."""
import ctypes
import os
import platform
import psutil
from permission_manager import get_permission_manager, ok, error


def get_cpu_info():
    data = {"utilization_percent": psutil.cpu_percent(interval=0.3),
            "physical_cores": psutil.cpu_count(logical=False),
            "logical_cores": psutil.cpu_count(logical=True)}
    try:
        freq = psutil.cpu_freq()
        data["frequency_mhz"] = round(freq.current, 1) if freq and freq.current > 0 else None
    except (OSError, NotImplementedError):
        data["frequency_mhz"] = None
    if hasattr(psutil, "sensors_temperatures"):
        try:
            temps = psutil.sensors_temperatures()
            cpu = {k: [round(t.current, 1) for t in vals if t.current is not None]
                   for k, vals in temps.items() if k.lower() in {"coretemp", "k10temp", "cpu_thermal", "zenpower"}}
            if any(cpu.values()):
                data["temperature_c"] = cpu
        except (OSError, NotImplementedError):
            pass
    return ok("CPU readings sampled.", **data)


def get_ram_info():
    ram = psutil.virtual_memory()
    return ok("RAM readings sampled.", total_gib=round(ram.total / 2**30, 2),
              used_gib=round(ram.used / 2**30, 2), available_gib=round(ram.available / 2**30, 2),
              utilization_percent=ram.percent)


def get_disk_info():
    # Read-only metrics; never accepts arbitrary drive modifications.
    root = os.environ.get("SystemDrive", "C:") + "\\" if os.name == "nt" else "/"
    disk = psutil.disk_usage(root)
    return ok("Disk readings sampled.", drive=root, total_gib=round(disk.total / 2**30, 2),
              used_gib=round(disk.used / 2**30, 2), free_gib=round(disk.free / 2**30, 2),
              utilization_percent=disk.percent)


def get_system_health():
    return ok("Live system readings (not a hardware diagnostic).", platform=platform.system(),
              cpu=get_cpu_info(), ram=get_ram_info(), disk=get_disk_info())


def get_battery_info():
    battery = psutil.sensors_battery()
    if battery is None:
        return ok("Battery information is unavailable.", available=False)
    return ok("Battery readings sampled.", available=True, percent=battery.percent,
              plugged_in=battery.power_plugged,
              seconds_left=battery.secsleft if battery.secsleft >= 0 else None)


def _recycle_query(shell32):
    from ctypes import wintypes
    class SHQUERYRBINFO(ctypes.Structure):
        # Shell API structure uses 8-byte alignment on 64-bit Windows, 1-byte on x86.
        if ctypes.sizeof(ctypes.c_void_p) == 4:
            _pack_ = 1
        _fields_ = [("cbSize", wintypes.DWORD), ("i64Size", ctypes.c_longlong),
                    ("i64NumItems", ctypes.c_longlong)]
    query = shell32.SHQueryRecycleBinW
    query.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(SHQUERYRBINFO)]
    query.restype = ctypes.c_long
    info = SHQUERYRBINFO()
    info.cbSize = ctypes.sizeof(info)
    hr = query("", ctypes.byref(info))
    if hr != 0:
        return None
    return {"items": info.i64NumItems, "bytes": info.i64Size}


def _empty_recycle_bin_native():
    if os.name != "nt":
        return error("Recycle Bin API is only available on Windows. Nothing was deleted.")
    from ctypes import wintypes
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    before = _recycle_query(shell32)
    if before is not None and before["items"] == 0:
        return ok("Recycle Bin is already empty.", before=before, after=before)
    func = shell32.SHEmptyRecycleBinW
    func.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.DWORD]
    func.restype = ctypes.c_long
    hr = func(None, None, 0x1 | 0x2 | 0x4)
    after = _recycle_query(shell32)
    details = {"hresult": f"0x{hr & 0xffffffff:08X}", "before": before, "after": after}
    if hr != 0:
        return error("Windows reported a Recycle Bin error; inspect the remaining items.", **details)
    if after is not None and after["items"] != 0:
        return error("Windows returned success but items remain in the Recycle Bin.", **details)
    return ok("Windows reported that the Recycle Bin was emptied." if after is None
              else "Recycle Bin emptied; Windows reports zero remaining items.", **details)


def empty_recycle_bin(*, manager=None, confirmation_id=None):
    p = manager or get_permission_manager()
    pending = p.require_confirmation("empty_recycle_bin", {},
                                     "Permanently empty the Recycle Bin on all drives? This cannot be undone.",
                                     confirmation_id)
    if pending:
        return pending
    return _empty_recycle_bin_native()
