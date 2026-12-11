"""Filesystem identity and non-link deletion helpers for reviewed library plans."""

import os
import stat


class UnsafePath(ValueError):
    """The reviewed regular file can no longer be deleted safely."""


def _reparse(info):
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & 0x400)


def _identity(info):
    return info.st_dev, info.st_ino


def safe_directory(path):
    if not path.is_absolute() or ".." in path.parts:
        raise UnsafePath("Unsicherer Bibliothekspfad.")
    try:
        for directory in (*reversed(path.parents), path):
            current = directory.lstat()
            if _reparse(current) or not stat.S_ISDIR(current.st_mode):
                raise UnsafePath("Verknüpfungen und Umleitungen werden nicht verfolgt.")
    except FileNotFoundError:
        return False
    return True


def _stamp(info, parent):
    if _reparse(info) or not stat.S_ISREG(info.st_mode):
        raise UnsafePath("Keine reguläre Datei; Verknüpfungen werden nicht entfernt.")
    if not info.st_ino or info.st_nlink != 1:
        raise UnsafePath("Dateiidentität fehlt oder die Datei ist mehrfach verlinkt.")
    return (*parent, *_identity(info), info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def file_stamp(path):
    if not safe_directory(path.parent):
        raise FileNotFoundError(path)
    return _stamp(path.lstat(), _identity(path.parent.lstat()))


def unlink_verified(path, stamp):
    if file_stamp(path) != stamp:
        raise UnsafePath("Datei wurde nach der Vorschau geändert.")
    if os.name == "nt":
        _unlink_windows(path, stamp)
    else:
        _unlink_posix(path, stamp)


def _directory_stamp(info, parent):
    if _reparse(info) or not stat.S_ISDIR(info.st_mode) or not info.st_ino:
        raise UnsafePath("Kein eindeutig identifizierbarer Ordner.")
    return (*parent, *_identity(info))


def directory_stamp(path):
    if path == path.parent or not safe_directory(path.parent):
        raise FileNotFoundError(path)
    return _directory_stamp(path.lstat(), _identity(path.parent.lstat()))


def rmdir_verified(path, stamp):
    """Remove only the reviewed directory, and only if it is empty."""
    if directory_stamp(path) != stamp:
        raise UnsafePath("Ordner wurde nach der Vorschau geändert.")
    if os.name == "nt":
        _unlink_windows(path, stamp, directory=True)
    else:
        _unlink_posix(path, stamp, directory=True)


def _unlink_posix(path, stamp, *, directory=False):
    flags = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
    descriptor = os.open(path.anchor, flags)
    try:
        for segment in path.parent.parts[1:]:
            descendant = os.open(segment, flags, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = descendant
        identity = _identity(os.fstat(descriptor))
        current = os.stat(path.name, follow_symlinks=False, dir_fd=descriptor)
        if directory:
            if _directory_stamp(current, identity) != stamp:
                raise UnsafePath("Ordner wurde nach der Vorschau geändert.")
            os.rmdir(path.name, dir_fd=descriptor)
        else:
            if _stamp(current, identity) != stamp:
                raise UnsafePath("Datei wurde nach der Vorschau geändert.")
            os.unlink(path.name, dir_fd=descriptor)
    finally:
        os.close(descriptor)


def _unlink_windows(path, stamp, *, directory=False):
    """Delete the verified open file handle, not a path that could be swapped later."""
    import ctypes as c
    from ctypes import wintypes as w

    class FileInformation(c.Structure):
        _fields_ = [
            ("attributes", w.DWORD), ("created", w.FILETIME), ("accessed", w.FILETIME),
            ("written", w.FILETIME), ("volume", w.DWORD), ("size_high", w.DWORD),
            ("size_low", w.DWORD), ("links", w.DWORD), ("index_high", w.DWORD), ("index_low", w.DWORD),
        ]

    class FileId(c.Structure):
        _fields_ = [("volume", c.c_ulonglong), ("identifier", c.c_ubyte * 16)]

    class FileBasic(c.Structure):
        _fields_ = [(name, c.c_longlong) for name in ("created", "accessed", "written", "changed")]
        _fields_.append(("attributes", w.DWORD))

    kernel = c.WinDLL("kernel32", use_last_error=True)
    open_file = kernel.CreateFileW
    open_file.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE]
    open_file.restype = w.HANDLE
    basic = kernel.GetFileInformationByHandle
    basic.argtypes = [w.HANDLE, c.POINTER(FileInformation)]
    basic.restype = w.BOOL
    identity = kernel.GetFileInformationByHandleEx
    identity.argtypes = [w.HANDLE, c.c_int, w.LPVOID, w.DWORD]
    identity.restype = w.BOOL
    disposition = kernel.SetFileInformationByHandle
    disposition.argtypes = [w.HANDLE, c.c_int, w.LPVOID, w.DWORD]
    disposition.restype = w.BOOL
    close = kernel.CloseHandle
    close.argtypes = [w.HANDLE]
    close.restype = w.BOOL

    # DELETE | FILE_READ_ATTRIBUTES, share all, OPEN_EXISTING, OPEN_REPARSE_POINT.
    flags = 0x00200000 | (0x02000000 if directory else 0)  # BACKUP_SEMANTICS opens directories.
    handle = open_file(str(path), 0x10080, 7, None, 3, flags, None)
    if handle == c.c_void_p(-1).value:
        raise c.WinError(c.get_last_error())
    try:
        info, fid = FileInformation(), FileId()
        if not basic(handle, c.byref(info)):
            raise c.WinError(c.get_last_error())
        old_index = (info.index_high << 32) | info.index_low
        if identity(handle, 18, c.byref(fid), c.sizeof(fid)):  # FileIdInfo, 128-bit if supported
            object_id = (fid.volume, int.from_bytes(fid.identifier, "little") or old_index)
        else:
            object_id = (info.volume, old_index)
        size = (info.size_high << 32) | info.size_low
        timing = FileBasic()
        if identity(handle, 0, c.byref(timing), c.sizeof(timing)):  # FileBasicInfo
            attributes, written = timing.attributes, timing.written
        else:
            attributes = info.attributes
            written = (info.written.dwHighDateTime << 32) | info.written.dwLowDateTime
        written_ns = (written - 116444736000000000) * 100
        if directory:
            if (not attributes & 0x10 or attributes & 0x400 or object_id != stamp[2:4]
                    or directory_stamp(path) != stamp):
                raise UnsafePath("Ordner wurde nach der Vorschau geändert.")
        elif (attributes & (0x10 | 0x400) or info.links != 1 or object_id != stamp[2:4]
              or size != stamp[4] or written_ns != stamp[5] or file_stamp(path) != stamp):
            raise UnsafePath("Datei wurde nach der Vorschau geändert.")
        delete_flag = c.c_ubyte(1)  # FILE_DISPOSITION_INFO.DeleteFile is BOOLEAN.
        if not disposition(handle, 4, c.byref(delete_flag), c.sizeof(delete_flag)):
            raise c.WinError(c.get_last_error())
    finally:
        close(handle)
