using System;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;
using Microsoft.Win32.SafeHandles;

// Exact-path metadata monitoring for the two files explicitly selected in Compare files.
// Reads only filesystem metadata for the two selected paths (never watches folders,
// never touches sibling files, and never scans file contents). Checks are single-flight,
// bounded in cadence, generation-guarded against stale callbacks, and paused/stopped
// whenever the window is inactive, locked, closed, cancelled, or selection changes.
public enum ParallelReviewChangeKind {
    None = 0,
    Modified = 1,
    Missing = 2
}

public sealed class ParallelReviewFileStamp {
    public readonly bool Exists;
    public readonly bool IsMissing;
    public readonly long Length;
    public readonly long LastWriteUtcTicks;
    public readonly long CreationUtcTicks;
    public readonly long ChangeUtcTicks;
    public readonly uint VolumeSerial;
    public readonly ulong FileIndex;
    public readonly uint Attributes;
    public readonly int ErrorCode;

    const uint FileReadAttributes = 0x00000080;
    const uint FileShareAll = 0x00000001 | 0x00000002 | 0x00000004;
    const uint OpenExisting = 3;
    const uint FileFlagOpenReparsePoint = 0x00200000;
    const uint FileFlagBackupSemantics = 0x02000000; // needed to open a folder
    const uint FileAttributeDirectory = 0x00000010;
    const uint FileAttributeReparsePoint = 0x00000400;
    const uint FileAttributeOffline = 0x00001000;
    const uint FileAttributeRecallOnDataAccess = 0x00400000;
    const uint NameSurrogateTag = 0x20000000;
    const int FileBasicInfoClass = 0;
    const int FileAttributeTagInfoClass = 9;

    const int ErrorFileNotFound = 2;
    const int ErrorPathNotFound = 3;
    const int ErrorNotReady = 21;
    const int ErrorInvalidName = 123;
    const int ErrorBadPathname = 161;

    [StructLayout(LayoutKind.Sequential)]
    struct ByHandleFileInformation {
        public uint FileAttributes;
        public uint CreationTimeLow;
        public uint CreationTimeHigh;
        public uint LastAccessTimeLow;
        public uint LastAccessTimeHigh;
        public uint LastWriteTimeLow;
        public uint LastWriteTimeHigh;
        public uint VolumeSerialNumber;
        public uint FileSizeHigh;
        public uint FileSizeLow;
        public uint NumberOfLinks;
        public uint FileIndexHigh;
        public uint FileIndexLow;
    }

    [StructLayout(LayoutKind.Sequential)]
    struct FileBasicInfo {
        public long CreationTime;
        public long LastAccessTime;
        public long LastWriteTime;
        public long ChangeTime;
        public uint FileAttributes;
    }

    [StructLayout(LayoutKind.Sequential)]
    struct FileAttributeTagInfo {
        public uint FileAttributes;
        public uint ReparseTag;
    }

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern SafeFileHandle CreateFile(
        string lpFileName,
        uint dwDesiredAccess,
        uint dwShareMode,
        IntPtr lpSecurityAttributes,
        uint dwCreationDisposition,
        uint dwFlagsAndAttributes,
        IntPtr hTemplateFile);

    [DllImport("kernel32.dll", SetLastError = true)]
    static extern bool GetFileInformationByHandle(
        SafeFileHandle hFile,
        out ByHandleFileInformation lpFileInformation);

    [DllImport("kernel32.dll", SetLastError = true)]
    static extern bool GetFileInformationByHandleEx(
        SafeFileHandle hFile,
        int fileInformationClass,
        out FileBasicInfo lpFileInformation,
        uint dwBufferSize);

    [DllImport("kernel32.dll", SetLastError = true)]
    static extern bool GetFileInformationByHandleEx(
        SafeFileHandle hFile,
        int fileInformationClass,
        out FileAttributeTagInfo lpFileInformation,
        uint dwBufferSize);

    // A link stands in for another file or folder: a symlink or a junction. Windows sets the
    // name-surrogate bit in their tags. Everything OneDrive syncs is a reparse point too, but
    // it is the file itself. A tag that cannot be read (0) counts as a link.
    public static bool IsLinkTag(uint tag) {
        return tag == 0 || (tag & NameSurrogateTag) != 0;
    }

    // True for a link at exactly this path. Throws when the attributes cannot be read.
    public static bool IsLink(string path) {
        uint attributes = (uint)File.GetAttributes(path);
        if ((attributes & FileAttributeReparsePoint) == 0) return false;
        if (Path.DirectorySeparatorChar != '\\') return true;
        using (SafeFileHandle handle = CreateFile(path, FileReadAttributes, FileShareAll, IntPtr.Zero,
            OpenExisting, FileFlagOpenReparsePoint | FileFlagBackupSemantics, IntPtr.Zero)) {
            return handle == null || handle.IsInvalid || IsLink(handle, attributes);
        }
    }

    static bool IsLink(SafeFileHandle handle, uint attributes) {
        if ((attributes & FileAttributeReparsePoint) == 0) return false;
        FileAttributeTagInfo info;
        return !GetFileInformationByHandleEx(handle, FileAttributeTagInfoClass, out info, (uint)Marshal.SizeOf(typeof(FileAttributeTagInfo))) ||
            IsLinkTag(info.ReparseTag);
    }

    // The contents are in the cloud and not on this PC: reading the file would start a download.
    public static bool IsOnlineOnly(string path) {
        return IsOnlineOnly((uint)File.GetAttributes(path));
    }

    public static bool IsOnlineOnly(uint attributes) {
        return (attributes & (FileAttributeOffline | FileAttributeRecallOnDataAccess)) != 0;
    }

    public ParallelReviewFileStamp(
        bool exists,
        bool isMissing,
        long length,
        long lastWriteUtcTicks,
        long creationUtcTicks,
        long changeUtcTicks,
        uint volumeSerial,
        ulong fileIndex,
        uint attributes,
        int errorCode) {
        Exists = exists;
        IsMissing = isMissing;
        Length = length;
        LastWriteUtcTicks = lastWriteUtcTicks;
        CreationUtcTicks = creationUtcTicks;
        ChangeUtcTicks = changeUtcTicks;
        VolumeSerial = volumeSerial;
        FileIndex = fileIndex;
        Attributes = attributes;
        ErrorCode = errorCode;
    }

    public static ParallelReviewFileStamp Missing(int errorCode) {
        return new ParallelReviewFileStamp(false, true, 0, 0, 0, 0, 0, 0, 0, errorCode);
    }

    public static ParallelReviewFileStamp Inaccessible(int errorCode) {
        return new ParallelReviewFileStamp(false, false, 0, 0, 0, 0, 0, 0, 0, errorCode);
    }

    public static ParallelReviewFileStamp Capture(string path) {
        if (String.IsNullOrWhiteSpace(path)) return Missing(ErrorFileNotFound);
        if (Path.DirectorySeparatorChar == '\\') return CaptureWindows(path);
        return CapturePortable(path);
    }

    static ParallelReviewFileStamp CaptureWindows(string path) {
        try {
            using (SafeFileHandle handle = CreateFile(
                path,
                FileReadAttributes,
                FileShareAll,
                IntPtr.Zero,
                OpenExisting,
                FileFlagOpenReparsePoint,
                IntPtr.Zero)) {
                if (handle == null || handle.IsInvalid) {
                    int err = Marshal.GetLastWin32Error();
                    if (err == ErrorFileNotFound || err == ErrorPathNotFound ||
                        err == ErrorNotReady || err == ErrorInvalidName || err == ErrorBadPathname ||
                        Directory.Exists(path)) {
                        return Missing(err);
                    }
                    return Inaccessible(err);
                }

                ByHandleFileInformation info;
                if (!GetFileInformationByHandle(handle, out info)) {
                    return Inaccessible(Marshal.GetLastWin32Error());
                }
                if ((info.FileAttributes & FileAttributeDirectory) != 0 || IsLink(handle, info.FileAttributes)) {
                    return Missing(0);
                }

                long changeTicks = 0;
                FileBasicInfo basic;
                if (GetFileInformationByHandleEx(handle, FileBasicInfoClass, out basic, (uint)Marshal.SizeOf(typeof(FileBasicInfo)))) {
                    changeTicks = basic.ChangeTime;
                }

                long length = ((long)info.FileSizeHigh << 32) | info.FileSizeLow;
                long lastWrite = ((long)info.LastWriteTimeHigh << 32) | info.LastWriteTimeLow;
                long creation = ((long)info.CreationTimeHigh << 32) | info.CreationTimeLow;
                ulong fileIndex = ((ulong)info.FileIndexHigh << 32) | info.FileIndexLow;

                return new ParallelReviewFileStamp(
                    true,
                    false,
                    length,
                    lastWrite,
                    creation,
                    changeTicks,
                    info.VolumeSerialNumber,
                    fileIndex,
                    info.FileAttributes,
                    0);
            }
        } catch (Exception) {
            return Inaccessible(-1);
        }
    }

    static ParallelReviewFileStamp CapturePortable(string path) {
        try {
            if (Directory.Exists(path) || !File.Exists(path)) return Missing(ErrorFileNotFound);
            FileAttributes attrs = File.GetAttributes(path);
            if ((attrs & (FileAttributes.Directory | FileAttributes.ReparsePoint)) != 0) return Missing(0);
            var fi = new FileInfo(path);
            if (!fi.Exists) return Missing(ErrorFileNotFound);
            return new ParallelReviewFileStamp(
                true,
                false,
                fi.Length,
                fi.LastWriteTimeUtc.Ticks,
                fi.CreationTimeUtc.Ticks,
                0,
                0,
                0,
                (uint)attrs,
                0);
        } catch (FileNotFoundException) {
            return Missing(ErrorFileNotFound);
        } catch (DirectoryNotFoundException) {
            return Missing(ErrorPathNotFound);
        } catch (Exception) {
            return Inaccessible(-1);
        }
    }

    public ParallelReviewChangeKind CompareTo(ParallelReviewFileStamp current) {
        if (current == null || !current.Exists) {
            if (current == null || current.IsMissing) return ParallelReviewChangeKind.Missing;
            return ParallelReviewChangeKind.Modified;
        }
        if (!Exists) return ParallelReviewChangeKind.Modified;
        // LastAccessTime is intentionally excluded because reading the file during comparison must not trigger staleness.
        if (Length != current.Length ||
            LastWriteUtcTicks != current.LastWriteUtcTicks ||
            CreationUtcTicks != current.CreationUtcTicks ||
            ChangeUtcTicks != current.ChangeUtcTicks ||
            VolumeSerial != current.VolumeSerial ||
            FileIndex != current.FileIndex ||
            Attributes != current.Attributes) {
            return ParallelReviewChangeKind.Modified;
        }
        return ParallelReviewChangeKind.None;
    }
}

public sealed class ParallelReviewPairChange {
    public readonly int Generation;
    public readonly ParallelReviewChangeKind LeftChange;
    public readonly ParallelReviewChangeKind RightChange;

    public bool HasChange {
        get { return LeftChange != ParallelReviewChangeKind.None || RightChange != ParallelReviewChangeKind.None; }
    }

    public ParallelReviewPairChange(int generation, ParallelReviewChangeKind leftChange, ParallelReviewChangeKind rightChange) {
        Generation = generation;
        LeftChange = leftChange;
        RightChange = rightChange;
    }
}

public sealed class ParallelReviewPairMonitor : IDisposable {
    public const int DefaultPollIntervalMs = 400;
    public const int MinPollIntervalMs = 50;
    public const int MaxPollIntervalMs = 5000;

    readonly object gate = new object();
    readonly Action<ParallelReviewPairChange> onChanged;
    readonly Func<string, ParallelReviewFileStamp> stampReader;
    readonly int pollIntervalMs;
    readonly Timer timer;

    string leftPath;
    string rightPath;
    ParallelReviewFileStamp leftBaseline;
    ParallelReviewFileStamp rightBaseline;
    int generation;
    bool observing;
    bool active;
    bool disposed;
    bool recheckRequested;
    int probeInFlight;
    int checkCount;

    public ParallelReviewPairMonitor(
        Action<ParallelReviewPairChange> onChangedCallback,
        int intervalMs = DefaultPollIntervalMs,
        Func<string, ParallelReviewFileStamp> reader = null) {
        onChanged = onChangedCallback;
        stampReader = reader ?? ParallelReviewFileStamp.Capture;
        if (intervalMs < MinPollIntervalMs) pollIntervalMs = MinPollIntervalMs;
        else if (intervalMs > MaxPollIntervalMs) pollIntervalMs = MaxPollIntervalMs;
        else pollIntervalMs = intervalMs;
        timer = new Timer(ProbeTick, null, Timeout.Infinite, Timeout.Infinite);
    }

    public bool IsObserving {
        get { lock (gate) { return !disposed && observing; } }
    }

    public bool IsPollingActive {
        get { lock (gate) { return !disposed && observing && active; } }
    }

    public int CurrentGeneration {
        get { lock (gate) { return generation; } }
    }

    public int CheckCount {
        get { return Volatile.Read(ref checkCount); }
    }

    public int Start(
        string left,
        string right,
        ParallelReviewFileStamp leftStamp,
        ParallelReviewFileStamp rightStamp,
        bool isActive) {
        lock (gate) {
            if (disposed) return 0;
            generation++;
            leftPath = left;
            rightPath = right;
            leftBaseline = leftStamp;
            rightBaseline = rightStamp;
            observing = !String.IsNullOrWhiteSpace(left) && !String.IsNullOrWhiteSpace(right) && leftStamp != null && rightStamp != null;
            active = isActive;
            recheckRequested = false;
            if (observing && active) {
                ScheduleLocked(pollIntervalMs);
            } else {
                DisarmLocked();
            }
            return generation;
        }
    }

    public void SetActive(bool isActive) {
        lock (gate) {
            if (disposed) return;
            if (active == isActive) return;
            active = isActive;
            if (!observing) {
                DisarmLocked();
                return;
            }
            if (!active) {
                recheckRequested = false;
                DisarmLocked();
            } else {
                ScheduleImmediateLocked();
            }
        }
    }

    public void CheckNow() {
        lock (gate) {
            if (disposed || !observing || !active) return;
            ScheduleImmediateLocked();
        }
    }

    public void Stop() {
        lock (gate) {
            if (disposed) return;
            generation++;
            observing = false;
            recheckRequested = false;
            leftPath = null;
            rightPath = null;
            leftBaseline = null;
            rightBaseline = null;
            DisarmLocked();
        }
    }

    public void Dispose() {
        lock (gate) {
            if (disposed) return;
            disposed = true;
            generation++;
            observing = false;
            active = false;
            recheckRequested = false;
            leftPath = null;
            rightPath = null;
            leftBaseline = null;
            rightBaseline = null;
            try { timer.Change(Timeout.Infinite, Timeout.Infinite); } catch (ObjectDisposedException) { }
            try { timer.Dispose(); } catch (Exception) { }
        }
    }

    void ScheduleLocked(int delayMs) {
        if (Volatile.Read(ref probeInFlight) != 0) {
            if (delayMs == 0) recheckRequested = true;
            return;
        }
        try { timer.Change(delayMs, Timeout.Infinite); } catch (ObjectDisposedException) { }
    }

    void ScheduleImmediateLocked() {
        if (Volatile.Read(ref probeInFlight) != 0) {
            recheckRequested = true;
            return;
        }
        try { timer.Change(0, Timeout.Infinite); } catch (ObjectDisposedException) { }
    }

    void DisarmLocked() {
        try { timer.Change(Timeout.Infinite, Timeout.Infinite); } catch (ObjectDisposedException) { }
    }

    public static ParallelReviewPairChange CompareStamps(
        ParallelReviewFileStamp leftBase,
        ParallelReviewFileStamp rightBase,
        ParallelReviewFileStamp leftNow,
        ParallelReviewFileStamp rightNow,
        int generation) {
        ParallelReviewChangeKind lKind = leftBase == null ? ParallelReviewChangeKind.None : leftBase.CompareTo(leftNow);
        ParallelReviewChangeKind rKind = rightBase == null ? ParallelReviewChangeKind.None : rightBase.CompareTo(rightNow);
        return new ParallelReviewPairChange(generation, lKind, rKind);
    }

    void ProbeTick(object state) {
        if (Interlocked.CompareExchange(ref probeInFlight, 1, 0) != 0) return;

        ParallelReviewPairChange detected = null;
        Action<ParallelReviewPairChange> callback = null;
        try {
            int gen;
            string lPath;
            string rPath;
            ParallelReviewFileStamp lBase;
            ParallelReviewFileStamp rBase;
            lock (gate) {
                if (disposed || !observing || !active || leftBaseline == null || rightBaseline == null) return;
                gen = generation;
                lPath = leftPath;
                rPath = rightPath;
                lBase = leftBaseline;
                rBase = rightBaseline;
            }

            Interlocked.Increment(ref checkCount);
            ParallelReviewFileStamp lNow;
            ParallelReviewFileStamp rNow;
            try {
                lNow = stampReader(lPath);
                rNow = stampReader(rPath);
            } catch (Exception) {
                lNow = ParallelReviewFileStamp.Inaccessible(-1);
                rNow = ParallelReviewFileStamp.Inaccessible(-1);
            }
            ParallelReviewPairChange pairChange = CompareStamps(lBase, rBase, lNow, rNow, gen);

            lock (gate) {
                if (disposed || !observing || !active || gen != generation) return;
                if (pairChange.HasChange) {
                    observing = false;
                    generation++;
                    recheckRequested = false;
                    leftPath = null;
                    rightPath = null;
                    leftBaseline = null;
                    rightBaseline = null;
                    DisarmLocked();
                    detected = pairChange;
                    callback = onChanged;
                }
            }
        } finally {
            lock (gate) {
                Volatile.Write(ref probeInFlight, 0);
                if (!disposed && observing && active) {
                    if (recheckRequested) {
                        recheckRequested = false;
                        try { timer.Change(0, Timeout.Infinite); } catch (ObjectDisposedException) { }
                    } else {
                        try { timer.Change(pollIntervalMs, Timeout.Infinite); } catch (ObjectDisposedException) { }
                    }
                }
            }
        }

        if (detected != null && callback != null) {
            try { callback(detected); } catch (Exception) { }
        }
    }
}
