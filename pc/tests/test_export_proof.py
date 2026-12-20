"""Export proof (pc/features/ExportProof.cs): the same C# 5 source the app
compiles, built here for .NET 8 with a small line driver, and run against
synthetic PDF and ZIP files written while it polls. Covers a new export
arriving, partial writes, an unchanged old export, corrupt and oversized
files, refused paths, links and cancellation. The Windows-only guards (drive
type, final path, hard links, sharing violations) are not run here."""

import io
import os
from pathlib import Path
import shutil
import subprocess
import time
import zipfile

import pytest

PC = Path(__file__).resolve().parents[1]
ROOT = PC.parent
TICK = 0.3

PROJECT = """<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <OutputType>Exe</OutputType>
    <TargetFramework>net8.0</TargetFramework>
    <LangVersion>5</LangVersion>
    <Nullable>disable</Nullable>
    <ImplicitUsings>disable</ImplicitUsings>
    <EnableDefaultCompileItems>false</EnableDefaultCompileItems>
    <GenerateAssemblyInfo>false</GenerateAssemblyInfo>
    <AssemblyName>ExportProofCheck</AssemblyName>
    <InvariantGlobalization>true</InvariantGlobalization>
  </PropertyGroup>
  <ItemGroup>
    <Compile Include="SOURCE" />
    <Compile Include="Program.cs" />
  </ItemGroup>
</Project>
"""

# One command per line, tab separated: arm ID PATH, poll ID, cancel ID.
DRIVER = r"""
using System;
using System.Collections.Generic;
using System.IO;
using System.Threading;

// Only the Windows branch calls it; here it must never run.
static class LocalText {
    public static string Identity(FileStream stream,string path){throw new InvalidOperationException("LocalText off Windows");}
}

static class Program {
    static void Main(){
        var proofs=new Dictionary<string,ExportProof>();
        var cancelled=new CancellationTokenSource();cancelled.Cancel();
        string line;
        while((line=Console.In.ReadLine())!=null){
            string[] a=line.Split('\t');
            string answer;
            try{
                if(a[0]=="arm"){proofs[a[1]]=new ExportProof(a[2]);answer="ok";}
                else{
                    string r=proofs[a[1]].Poll(a[0]=="cancel"?cancelled.Token:CancellationToken.None);
                    answer=r==null?"wait":"done\t"+r;
                }
            }catch(Exception e){answer="throws\t"+e.GetType().Name+"\t"+e.Message;}
            Console.WriteLine(answer.Replace("\n"," "));
            Console.Out.Flush();
        }
    }
}
"""


def dotnet():
    found = os.environ.get("DOTNET") or shutil.which("dotnet")
    if not found and Path("/opt/dotnet/dotnet").exists():
        found = "/opt/dotnet/dotnet"
    return found


@pytest.fixture(scope="module")
def driver():
    exe = dotnet()
    if not exe:
        pytest.skip("no dotnet")
    env = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1")
    out = ROOT / ".tools" / "export_proof"
    out.mkdir(parents=True, exist_ok=True)
    (out / "check.csproj").write_text(PROJECT.replace("SOURCE", str(PC / "features" / "ExportProof.cs")))
    (out / "Program.cs").write_text(DRIVER)
    build = subprocess.run(
        [exe, "build", str(out / "check.csproj"), "-v", "q", "--artifacts-path", str(out / "artifacts")],
        capture_output=True,
        text=True,
        env=env,
        timeout=300,
    )
    assert build.returncode == 0, build.stdout + build.stderr
    dll = out / "artifacts" / "bin" / "check" / "debug" / "ExportProofCheck.dll"
    proc = subprocess.Popen([exe, str(dll)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env)

    def ask(*parts):
        proc.stdin.write("\t".join(str(p) for p in parts) + "\n")
        proc.stdin.flush()
        return proc.stdout.readline().rstrip("\n").split("\t")

    yield ask
    proc.stdin.close()
    proc.wait(timeout=10)


def pdf(note=b"synthetic"):
    """A small, well formed PDF with a correct cross-reference table."""
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [] /Count 0 /Note (" + note + b") >>"]
    data, offsets = bytearray(b"%PDF-1.7\n"), []
    for i, body in enumerate(objects, 1):
        offsets.append(len(data))
        data += b"%d 0 obj\n%s\nendobj\n" % (i, body)
    xref = len(data)
    data += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    data += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    data += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(data)


def zipped(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, body in files.items():
            z.writestr(name, body)
    return buf.getvalue()


def overrun(data):
    """The first central directory entry claims more packed data than there is room for."""
    cd = data.index(b"PK\x01\x02")
    return data[: cd + 20] + (len(data)).to_bytes(4, "little") + data[cd + 24 :]


def watch(ask, ids, seconds):
    """Poll every id each tick for up to `seconds`; returns {id: [answers]}, stopping an id at its result."""
    seen = {i: [] for i in ids}
    end = time.monotonic() + seconds
    while time.monotonic() < end and any(not s or s[-1][0] == "wait" for s in seen.values()):
        for i, s in seen.items():
            if not s or s[-1][0] == "wait":
                s.append(ask("poll", i))
        time.sleep(TICK)
    return seen


def private(message, tmp_path, *secrets):
    return str(tmp_path) not in message and not any(s in message for s in secrets)


def test_a_new_pdf_and_zip_arrive(driver, tmp_path):
    a, b = tmp_path / "Quarterly report.pdf", tmp_path / "Photos.zip"
    assert driver("arm", "pdf", a) == ["ok"] and driver("arm", "zip", b) == ["ok"]
    assert driver("poll", "pdf") == ["wait"] and driver("poll", "zip") == ["wait"]
    a.write_bytes(pdf(b"secret-note"))
    b.write_bytes(zipped({"one.txt": "secret-body", "two.txt": "x" * 5000}))
    seen = watch(driver, ["pdf", "zip"], 5)
    p, z = seen["pdf"][-1], seen["zip"][-1]
    assert p[0] == "done" and p[1].startswith(
        "The PDF export arrived (1 KB). Checked: it is new since watching started"
    ), p
    assert "a PDF header, an end marker and a cross-reference" in p[1] and "Not checked:" in p[1]
    assert z[0] == "done" and "its directory lists 2 files" in z[1] and "nothing was extracted" in z[1], z
    for m in (p[1], z[1]):
        assert private(m, tmp_path, "Quarterly", "Photos", "secret", "one.txt"), m
    # Settled across polls, not on first sight.
    assert len(seen["pdf"]) >= 3
    assert driver("poll", "pdf")[:2] == ["throws", "InvalidOperationException"]


def test_partial_writes_wait_for_the_rest(driver, tmp_path):
    a, b = tmp_path / "out.pdf", tmp_path / "out.zip"
    whole_pdf, whole_zip = pdf(b"x" * 4000), zipped({"a.txt": os.urandom(20000).hex()})
    driver("arm", "p", a)
    driver("arm", "z", b)
    a.write_bytes(whole_pdf[: len(whole_pdf) // 2])
    b.write_bytes(whole_zip[: len(whole_zip) * 2 // 3])
    # Settled but incomplete for 3 s, under the give-up time: still waiting.
    paused = watch(driver, ["p", "z"], 3)
    assert all(r == ["wait"] for s in paused.values() for r in s), paused
    with open(a, "ab") as f:
        f.write(whole_pdf[len(whole_pdf) // 2 :])
    with open(b, "ab") as f:
        f.write(whole_zip[len(whole_zip) * 2 // 3 :])
    done = watch(driver, ["p", "z"], 5)
    assert done["p"][-1][1].startswith("The PDF export arrived"), done
    assert done["z"][-1][1].startswith("The ZIP export arrived"), done


def test_an_unchanged_old_export_never_counts(driver, tmp_path):
    a, b = tmp_path / "old.pdf", tmp_path / "old.zip"
    old_pdf, old_zip = pdf(b"old"), zipped({"a.txt": "old"})
    a.write_bytes(old_pdf)
    b.write_bytes(old_zip)
    driver("arm", "p", a)
    driver("arm", "z", b)
    assert all(r == ["wait"] for s in watch(driver, ["p", "z"], 2).values() for r in s)
    # The same bytes written again: a new time, not new content.
    time.sleep(0.05)
    a.write_bytes(old_pdf)
    b.write_bytes(old_zip)
    assert all(r == ["wait"] for s in watch(driver, ["p", "z"], 2).values() for r in s)
    a.write_bytes(pdf(b"new"))
    b.write_bytes(zipped({"a.txt": "new"}))
    done = watch(driver, ["p", "z"], 5)
    assert done["p"][-1][0] == "done" and "arrived" in done["p"][-1][1], done
    assert done["z"][-1][0] == "done" and "arrived" in done["z"][-1][1], done


def test_a_corrupt_new_file_fails_once_it_stops_changing(driver, tmp_path):
    good = zipped({"a.txt": "hello", "b.txt": "there"})
    cases = {
        "garbage": (tmp_path / "g.pdf", b"secret-garbage " * 50, "not a complete PDF: it has no PDF header"),
        "no_eof": (tmp_path / "e.pdf", pdf()[:-7], "not a complete PDF: it has no end marker"),
        "bad_xref": (tmp_path / "x.pdf", pdf().replace(b"startxref\n", b"startxref\n9"), "its cross-reference points"),
        "zip_cut": (tmp_path / "c.zip", good[:-10], "not a complete ZIP: it has no ZIP directory at its end"),
        "zip_moved": (
            tmp_path / "m.zip",
            good[:-6] + (1).to_bytes(4, "little") + good[-2:],
            "its directory is not where",
        ),
        "zip_empty": (tmp_path / "n.zip", zipped({}), "not a complete ZIP"),
        "zip_overrun": (tmp_path / "o.zip", overrun(good), "an entry's data runs past the end of the file"),
    }
    for key, (path, _, _) in cases.items():
        assert driver("arm", key, path) == ["ok"]
    for path, data, _ in cases.values():
        path.write_bytes(data)
    early = watch(driver, list(cases), 3)
    assert all(r == ["wait"] for s in early.values() for r in s), early
    late = watch(driver, list(cases), 6)
    for key, (path, _, expect) in cases.items():
        result = late[key][-1]
        assert result[0] == "done" and expect in result[1] and "It was not counted." in result[1], (key, result)
        assert private(result[1], tmp_path, path.name, "secret"), result


def test_an_oversized_export_fails_without_being_read(driver, tmp_path):
    big = tmp_path / "huge.zip"
    driver("arm", "big", big)
    with open(big, "wb") as f:
        f.truncate(256 * 1024 * 1024 + 1)  # sparse: no real disk use
    seen = watch(driver, ["big"], 3)["big"]
    assert seen[-1] == ["done", "The new export is larger than 256 MB, so it was not checked or counted."], seen


def test_an_unchanged_oversized_old_file_is_not_reported(driver, tmp_path):
    big = tmp_path / "old-huge.pdf"
    with open(big, "wb") as f:
        f.truncate(256 * 1024 * 1024 + 1)
    driver("arm", "old", big)
    assert all(r == ["wait"] for r in watch(driver, ["old"], 2)["old"])


@pytest.mark.parametrize(
    "name", ["a.txt", "a.pdf.exe", "CON.pdf", "nul.zip", "missing/a.pdf", "a:b.pdf", "dir/../a.pdf"]
)
def test_refused_local_paths(driver, tmp_path, name):
    (tmp_path / "dir").mkdir()
    r = driver("arm", "x", str(tmp_path) + "/" + name)
    assert r[:2] == ["throws", "ArgumentException"] and private(r[2], tmp_path, name), r


@pytest.mark.parametrize(
    "path", ["a.pdf", r"C:\Users\a.pdf", r"\\server\share\a.pdf", r"\\?\C:\a.pdf", r"\\.\PhysicalDrive0\a.pdf", ""]
)
def test_refused_network_device_and_relative_paths(driver, path):
    r = driver("arm", "x", path)
    assert r == ["throws", "ArgumentException", "Choose a PDF or ZIP file on a disk inside this PC."], r


def test_links_and_folders_are_refused(driver, tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    (real / "a.pdf").write_bytes(pdf())
    (tmp_path / "linked").symlink_to(real, target_is_directory=True)
    (tmp_path / "link.pdf").symlink_to(real / "a.pdf")
    (tmp_path / "folder.zip").mkdir()
    assert driver("arm", "x", tmp_path / "linked" / "b.pdf") == [
        "throws",
        "ArgumentException",
        "Choose a folder without links.",
    ]
    assert (
        driver("arm", "x", tmp_path / "link.pdf")[2]
        == "Choose a file that is not a link or an online-only placeholder."
    )
    assert driver("arm", "x", tmp_path / "folder.zip")[2] == "Choose a file, not a folder."
    # A link put in its place after arming is refused, not followed.
    target = tmp_path / "later.pdf"
    assert driver("arm", "later", target) == ["ok"]
    target.symlink_to(real / "a.pdf")
    seen = watch(driver, ["later"], 2)["later"]
    assert seen[-1] == ["done", "The export became a link or an online-only placeholder, so it was not counted."], seen


def test_cancel_stops_polling(driver, tmp_path):
    a = tmp_path / "c.pdf"
    driver("arm", "c", a)
    a.write_bytes(pdf())
    assert driver("cancel", "c")[:2] == ["throws", "OperationCanceledException"]
    assert driver("poll", "c") == ["wait"]
