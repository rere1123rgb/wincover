# Release build + packaging for WinCover (PyInstaller onedir).
#
# NOTE: this file is intentionally ASCII-only (Windows PowerShell 5.1 reads a
# BOM-less file as ANSI). Korean text is built from \uXXXX escapes below.
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File build_release.ps1 -UpdateUrl https://host/path/version.json -Note feature -Items 'a','b'
#   powershell -ExecutionPolicy Bypass -File build_release.ps1            # dev build: no update check, no zip url
#
# -UpdateUrl : address of version.json baked into the build. Empty = dev build
#              (the app never checks for updates).
# -Note      : fix | behavior | feature = a short fixed text, first = the very first release, none = only the -Items
# -Items     : short "what changed" lines (max 10) written to version.json
# -ZipUrl    : override the zip address in version.json
#              (default: same folder as -UpdateUrl + /WinCover-app.zip)
# -NoZip     : build only; do not make dist\WinCover-app.zip / dist\version.json
# -Python    : python.exe to build with (default: the one on the PATH)
#
# -Repo      : GitHub "owner/name". Sets the update address to
#              https://github.com/<Repo>/releases/latest/download/version.json
#              and pins the zip address to this build's tag, so a client never
#              mixes a new version.json with an older zip.
#              The tag is v2026.12.24, the next ones of the same day v2026.12.24.2 ...
# -Publish   : (needs -Repo) build, then create the GitHub release via gh with
#              WinCover-<date>.zip (for people), WinCover-app.zip (the same file, for
#              updates) and version.json. It is created as a draft
#              with all files attached, then published and marked latest in one
#              step, so "latest/download/version.json" switches only when the zip
#              is there.
# -PublishOnly : (needs -Repo) publish the build that is already in dist\, so that
#              exactly the files that were tested are released. No new build.
#              The text on the release page comes from release\github.md.
param(
  [string]$Repo = "",
  [switch]$Publish,
  [switch]$PublishOnly,
  [string]$UpdateUrl = "",
  [ValidateSet("fix", "behavior", "feature", "first", "none")][string]$Note = "fix",
  [string[]]$Items = @(),
  [string]$ZipUrl = "",
  [switch]$NoZip,
  [string]$Python = "python"
)

$ErrorActionPreference = "Stop"

$src = Split-Path -Parent $MyInvocation.MyCommand.Path
$appName = "WinCover"
$versionPy = Join-Path $src "wincover\version.py"
$entry = "wincover_main.pyw"
$dist = Join-Path $src "dist"
$appDir = Join-Path $dist $appName
$zipPath = Join-Path $dist "$appName-app.zip"
$jsonPath = Join-Path $dist "version.json"

# The fixed notes.
$notes = @{
  fix      = [regex]::Unescape('\uBC84\uADF8\uB97C \uC218\uC815\uD588\uC5B4\uC694')
  behavior = [regex]::Unescape('\uBE44\uC815\uC0C1 \uB3D9\uC791\uC744 \uC218\uC815\uD588\uC5B4\uC694')
  none     = ''
  first    = [regex]::Unescape('\uCCAB \uBC84\uC804\uC774\uC5D0\uC694')
  feature  = [regex]::Unescape('\uC0C8\uB85C\uC6B4 \uAE30\uB2A5\uC744 \uCD94\uAC00\uD588\uC5B4\uC694')
}

if (($Publish -or $PublishOnly) -and -not $Repo) { throw "-Publish needs -Repo owner/name" }
if ($Publish -and $NoZip) { throw "-Publish cannot be combined with -NoZip" }
if ($Repo -and ($Repo -notmatch '^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$')) { throw "-Repo must look like owner/name" }
if ($Repo -and -not $UpdateUrl) { $UpdateUrl = "https://github.com/$Repo/releases/latest/download/version.json" }
if ($UpdateUrl -and ($UpdateUrl -notmatch '^https://')) { throw "-UpdateUrl must be an https:// address" }
if (-not (Test-Path (Join-Path $src $entry))) { throw "entry file missing: $entry" }

$productName = [regex]::Unescape('\uCC3D\uAC00\uB9AC\uAE30')

# Release what is in dist\ under the tag that version.json points to.
function Publish-Dist {
  $m = [IO.File]::ReadAllText($jsonPath, [Text.Encoding]::UTF8) | ConvertFrom-Json
  $title = "$productName $($m.date)"      # as the app shows its version
  if ((Get-FileHash $zipPath -Algorithm SHA256).Hash.ToLower() -ne $m.app.sha256) { throw "dist\version.json does not belong to dist\$appName-app.zip" }
  if ($m.app.url -notmatch ('^https://github\.com/' + [regex]::Escape($Repo) + '/releases/download/(v[0-9.]+)/' + "$appName-app\.zip$")) { throw "this build was not made for ${Repo}: $($m.app.url)" }
  $tag = $Matches[1]
  $named = Join-Path $dist "$appName-$($tag.Substring(1)).zip"
  Copy-Item -LiteralPath $zipPath -Destination $named -Force
  Write-Output "[publish] GitHub release $tag on $Repo..."
  $notesFile = Join-Path $dist "release_notes.md"
  $changes = (@($m.note) + @($m.items | ForEach-Object { "- $_" }) | Where-Object { $_ -and $_ -ne "- " }) -join "`n"
  $body = [IO.File]::ReadAllText((Join-Path $src "release\github.md"), [Text.Encoding]::UTF8).Replace("{changes}", $changes).Replace("{file}", (Split-Path -Leaf $named))
  [IO.File]::WriteAllText($notesFile, $body, (New-Object Text.UTF8Encoding($false)))
  & gh release create $tag $named $zipPath $jsonPath --repo $Repo --title $title --notes-file $notesFile --draft
  if ($LASTEXITCODE -ne 0) { throw "gh release create failed" }
  & gh release edit $tag --repo $Repo --draft=false --latest
  if ($LASTEXITCODE -ne 0) { throw "gh release publish failed (draft $tag left on GitHub)" }
  Remove-Item $notesFile -Force -ErrorAction SilentlyContinue
  Write-Output "      published: https://github.com/$Repo/releases/tag/$tag"
}
if ($PublishOnly) { Publish-Dist; return }

# 2026.12.24, or 2026.12.24.2, .3 ... when that day already has releases.
function Get-ReleaseName([string]$day) {
  $tags = @(& gh api "repos/$Repo/releases?per_page=100" --jq '.[].tag_name')
  if ($LASTEXITCODE -ne 0) { throw "cannot read the releases of $Repo" }
  $last = 0
  foreach ($t in $tags) {
    if ($t -match ('^v' + [regex]::Escape($day) + '(?:\.(\d+))?$')) {
      $n = if ($Matches[1]) { [int]$Matches[1] } else { 1 }
      if ($n -gt $last) { $last = $n }
    }
  }
  if ($last) { "$day.$($last + 1)" } else { $day }
}

# Helper python script (zip + privacy scan), written to TEMP and removed at the end.
$helperPy = Join-Path $env:TEMP ("wincover_build_helper_" + [guid]::NewGuid().ToString("N") + ".py")
$helperSrc = @'
import os, sys, zipfile

def bad_words():
    """This PC's home folder + the words in private_words.txt (kept out of the repository)."""
    out = [os.environ.get("USERPROFILE", ""), os.environ.get("USERNAME", "") + "\\Desktop"]
    path = os.environ.get("WC_PRIVATE_WORDS", "")
    if os.path.isfile(path):
        with open(path, encoding="utf-8-sig") as f:
            out += [line.strip() for line in f]
    return [w for w in out if len(w) >= 4]

BAD = bad_words()

def needles():
    out = []
    for b in BAD:
        for v in (b, b.replace("\\", "/")):
            out.append(v.lower().encode("utf-8"))
            out.append(v.lower().encode("utf-16-le"))
    return out

def scan_file(path, nd, keep=64):
    hits = set()
    tail = b""
    with open(path, "rb") as f:
        while True:
            buf = f.read(8 * 1024 * 1024)
            if not buf:
                break
            data = (tail + buf).lower()
            for n in nd:
                if n in data:
                    hits.add(n.decode("utf-16-le" if b"\x00" in n else "utf-8"))
            tail = buf[-keep:]
    return hits

def code_names(code):
    yield code.co_filename
    for c in code.co_consts:
        if hasattr(c, "co_filename"):
            yield from code_names(c)

def code_texts(x):
    """Every text kept in a code object (messages, docstrings ...)."""
    if isinstance(x, str):
        yield x
    elif isinstance(x, bytes):
        yield x.decode("latin-1")
    elif isinstance(x, (tuple, frozenset)):
        for c in x:
            yield from code_texts(c)
    elif hasattr(x, "co_consts"):
        yield from code_texts(x.co_consts)

def scan_pyz(build_dir):
    """Texts in the code objects inside PYZ: private words are an error (the update address may name the repository),
    absolute paths of source files only a warning. Returns the texts found."""
    try:
        from PyInstaller.archive.readers import ZlibArchiveReader
    except Exception as e:
        sys.exit("  PYZ check impossible: %r" % (e,))
    found, texts, url, seen = 0, [], os.environ.get("WC_UPDATE_URL", ""), 0
    for root, _, files in os.walk(build_dir):
        for fn in files:
            if not fn.lower().endswith(".pyz"):
                continue
            p = os.path.join(root, fn)
            try:
                r = ZlibArchiveReader(p)
                for name in r.toc:
                    try:
                        code = r.extract(name)
                    except Exception:
                        continue
                    if isinstance(code, tuple):
                        code = code[-1] if hasattr(code[-1], "co_filename") else code[0]
                    if not hasattr(code, "co_consts"):
                        continue
                    seen += 1
                    for t in code_texts(code):
                        low = (t.replace(url, "") if url else t).lower()
                        if any(b.lower() in low for b in BAD):
                            texts.append("%s: %r" % (name, t[:200]))
                    for fnm in code_names(code):
                        low = fnm.lower()
                        if any(b.lower() in low for b in BAD):
                            found += 1
                            if found <= 5:
                                print("  WARN PYZ co_filename: %s (%s)" % (fnm, name))
            except Exception as e:
                sys.exit("  PYZ check failed for %s: %r" % (p, e))
    if found:
        print("  WARN: %d code objects keep an absolute path inside PYZ (acceptable, reported)" % found)
    else:
        print("  PYZ co_filename: clean")
    if not seen:
        sys.exit("  PYZ check found no code to look at")
    print("  PYZ texts: %d modules, %s" % (seen, "%d private texts" % len(texts) if texts else "clean"))
    return texts

def cmd_scan(app_dir, build_dir):
    nd = needles()
    bad = []
    for root, _, files in os.walk(app_dir):
        for fn in files:
            p = os.path.join(root, fn)
            for h in scan_file(p, nd):
                bad.append((p, h))
    bad += [("PYZ " + t, "a private word") for t in scan_pyz(build_dir)]
    if bad:
        for p, h in bad:
            print("  FOUND '%s' in %s" % (h, p))
        sys.exit(2)
    print("  privacy scan (files): clean")

def cmd_zip(app_dir, out):
    if os.path.exists(out):
        os.remove(out)
    names = []
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for root, dirs, files in os.walk(app_dir):
            dirs.sort()
            for fn in sorted(files):
                p = os.path.join(root, fn)
                arc = "WinCover/" + os.path.relpath(p, app_dir).replace("\\", "/")
                z.write(p, arc)
                names.append(arc)
    if "WinCover/WinCover.exe" not in names:
        print("  zip has no WinCover/WinCover.exe")
        sys.exit(3)
    nd = needles()
    for n in names:
        low = n.lower().encode("utf-8", "replace")
        if any(x in low for x in nd):
            print("  FOUND private string in zip entry name: %s" % n)
            sys.exit(2)
    print("  zip entries: %d (names clean)" % len(names))

if __name__ == "__main__":
    if sys.argv[1] == "scan":
        cmd_scan(sys.argv[2], sys.argv[3])
    elif sys.argv[1] == "zip":
        cmd_zip(sys.argv[2], sys.argv[3])
'@
[IO.File]::WriteAllText($helperPy, $helperSrc, (New-Object Text.UTF8Encoding($false)))
# Extra words that must never ship (one per line). The file itself is git-ignored.
$env:WC_PRIVATE_WORDS = Join-Path $src "private_words.txt"
if (-not (Test-Path $env:WC_PRIVATE_WORDS)) { Write-Output "note   : no private_words.txt, scanning only for this PC's home folder" }

# Build stamp (yyyyMMddHHmm) = the update version number of this build.
$stamp = Get-Date -Format 'yyyyMMddHHmm'
$day = [datetime]::ParseExact($stamp, 'yyyyMMddHHmm', $null).ToString('yyyy.MM.dd')
$name = if ($Repo) { Get-ReleaseName $day } else { $day }
if ($Repo -and -not $ZipUrl) { $ZipUrl = "https://github.com/$Repo/releases/download/v$name/$appName-app.zip" }
Write-Output "source : $src"
Write-Output "stamp  : $stamp"
if ($UpdateUrl) { Write-Output "update : $UpdateUrl" } else { Write-Output "update : (none, dev build: the app will not check for updates)" }

# A running copy from dist\ locks its files; close only that one.
Get-Process $appName -ErrorAction SilentlyContinue |
  Where-Object { $_.Path -and $_.Path.StartsWith($appDir, [StringComparison]::OrdinalIgnoreCase) } |
  Stop-Process -Force
Start-Sleep -Milliseconds 400

$origBytes = [IO.File]::ReadAllBytes($versionPy)
Push-Location $src
try {
  # 1) Stamp wincover\version.py (restored in finally).
  $newVer = "# -*- coding: utf-8 -*-`r`n# Written by build_release.ps1 for this build.`r`nBUILD = $stamp`r`nNAME = `"$name`"`r`nUPDATE_URL = `"$UpdateUrl`"`r`n"
  [IO.File]::WriteAllBytes($versionPy, [Text.Encoding]::ASCII.GetBytes($newVer))

  # 2) PyInstaller onedir. Relative paths so the user name is not baked into .pyc.
  Write-Output "[1/4] PyInstaller..."
  $buildDir = "build"
  $excludes = @()
  foreach ($pkg in @("PySide6", "PyQt6", "PyQt5")) {
    foreach ($m in @("QtQml", "QtQuick", "QtQuickWidgets", "QtQuick3D", "Qt3DCore", "Qt3DRender", "Qt3DInput",
                     "Qt3DLogic", "Qt3DAnimation", "Qt3DExtras", "QtWebEngine", "QtWebEngineCore", "QtWebEngineWidgets",
                     "QtWebChannel", "QtMultimedia", "QtMultimediaWidgets", "QtPdf", "QtPdfWidgets", "QtSql",
                     "QtTest", "QtSvg", "QtSvgWidgets", "QtDesigner", "QtHelp", "QtCharts", "QtDataVisualization",
                     "QtBluetooth", "QtNfc", "QtSensors", "QtSerialPort", "QtPositioning", "QtLocation",
                     "QtRemoteObjects", "QtScxml", "QtTextToSpeech", "QtWebSockets")) {
      $excludes += "$pkg.$m"
    }
  }
  # "cffi" pulls in setuptools, jinja2, pywin32 ... from the installed Python; the app needs none of them.
  $excludes += @("tkinter", "numpy", "PIL.ImageQt", "PIL.ImageTk", "cffi", "setuptools", "pkg_resources",
                 "unittest", "pydoc", "pdb", "readline", "pyreadline3", "PIL._avif", "PIL.AvifImagePlugin")
  # Updates are downloaded with WinHTTP, so Python's own OpenSSL and network modules stay out.
  $excludes += @("ssl", "_ssl", "_hashlib", "http", "urllib.request", "ftplib", "xmlrpc", "socketserver", "asyncio", "multiprocessing")
  $pyArgs = @("-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--windowed", "--optimize", "2",
              "--name", $appName, "--distpath", "dist", "--workpath", $buildDir, "--specpath", $buildDir,
              "--paths", ".")
  foreach ($e in $excludes) { $pyArgs += @("--exclude-module", $e) }
  # File properties (also shown by Task Manager and the administrator prompt).
  $now = [datetime]::ParseExact($stamp, 'yyyyMMddHHmm', $null)
  $nums = "($($now.Year), $($now.Month), $($now.Day), $($now.Hour * 100 + $now.Minute))"
  $verText = $now.ToString('yyyy.MM.dd.HHmm')
  $verFile = Join-Path $src "$buildDir\version_info.txt"
  New-Item -ItemType Directory -Force (Split-Path -Parent $verFile) | Out-Null
  [IO.File]::WriteAllText($verFile, @"
VSVersionInfo(ffi=FixedFileInfo(filevers=$nums, prodvers=$nums, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[StringFileInfo([StringTable('041204B0', [
    StringStruct('FileDescription', '$productName'), StringStruct('FileVersion', '$verText'), StringStruct('InternalName', '$appName'),
    StringStruct('LegalCopyright', 'MIT License'), StringStruct('OriginalFilename', '$appName.exe'),
    StringStruct('ProductName', '$productName ($appName)'), StringStruct('ProductVersion', '$name')])]),
    VarFileInfo([VarStruct('Translation', [0x0412, 1200])])])
"@, (New-Object Text.UTF8Encoding($false)))
  $pyArgs += @("--version-file", $verFile)
  $ico = Join-Path $src "assets\wincover.ico"
  if (Test-Path $ico) { $pyArgs += @("--icon", $ico) }  # absolute: --specpath moves the base dir
  # GPU drawing module
  $gpuDll = Join-Path $src "native\out\wcgpu64.dll"
  if (-not (Test-Path $gpuDll)) { throw "native\out\wcgpu64.dll missing: run native\build.bat first" }
  $pyArgs += @("--add-data", "$gpuDll;native")
  # pictures and the icons, in one file
  $pack = Join-Path $src "$buildDir\assets.rcc"
  & $Python (Join-Path $src "tools\pack_assets.py") $pack
  if ($LASTEXITCODE -ne 0) { throw "packing the assets failed ($LASTEXITCODE)" }
  $pyArgs += @("--add-data", "$pack;.")
  # licenses of the bundled open-source software (required by the LGPL)
  $pyArgs += @("--add-data", "$(Join-Path $src 'licenses');licenses")
  $pyArgs += $entry
  & $Python @pyArgs
  if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed ($LASTEXITCODE)" }
  if (-not (Test-Path (Join-Path $appDir "$appName.exe"))) { throw "no build output at $appDir" }

  # First-run guide: release\*.txt goes into the app folder (shipped in the zip).
  $guides = @(Get-ChildItem -LiteralPath (Join-Path $src "release") -Filter "*.txt" -File -ErrorAction SilentlyContinue)
  if ($guides.Count -eq 0) { throw "first-run guide missing: put a .txt file in the release folder" }
  foreach ($g in $guides) { Copy-Item -LiteralPath $g.FullName -Destination $appDir -Force }

  # 3) Drop what the app never uses: Qt translations except Korean, the software OpenGL renderer,
  #    Qt's own TLS (updates use Python's) with the OpenSSL 3 DLLs it drags in from PATH, spare platform plugins.
  Write-Output "[2/4] pruning..."
  $internal = Join-Path $appDir "_internal"
  $qt = Join-Path $internal "PySide6"
  foreach ($x in @("$qt\opengl32sw.dll", "$qt\plugins\tls", "$qt\plugins\generic", "$qt\plugins\networkinformation",
                   "$qt\plugins\platforms\qminimal.dll", "$qt\plugins\platforms\qoffscreen.dll", "$qt\plugins\platforms\qdirect2d.dll",
                   "$internal\libcrypto-3-x64.dll", "$internal\libssl-3-x64.dll")) {
    if (Test-Path -LiteralPath $x) { Remove-Item -LiteralPath $x -Recurse -Force }
  }
  Get-ChildItem $appDir -Recurse -Directory -Filter translations -ErrorAction SilentlyContinue | ForEach-Object {
    Get-ChildItem $_.FullName -File | Where-Object { $_.Name -notmatch '_ko\.qm$' } | Remove-Item -Force
  }

  # 4) Privacy check on the built folder.
  Write-Output "[3/4] privacy scan..."
  $env:WC_UPDATE_URL = $UpdateUrl
  & $Python $helperPy scan $appDir (Join-Path $src $buildDir)
  if ($LASTEXITCODE -ne 0) { throw "privacy scan failed: private strings found in the build (see above)" }

  # 5) Zip + version.json.
  if ($NoZip) {
    Write-Output "[4/4] -NoZip: skipped zip and version.json"
  } else {
    Write-Output "[4/4] zip + version.json..."
    & $Python $helperPy zip $appDir $zipPath
    if ($LASTEXITCODE -ne 0) { throw "zip failed or private strings found in the zip list" }
    $zipSize = (Get-Item $zipPath).Length
    $zipSha = (Get-FileHash $zipPath -Algorithm SHA256).Hash.ToLower()

    if (-not $ZipUrl -and $UpdateUrl) { $ZipUrl = $UpdateUrl.Substring(0, $UpdateUrl.LastIndexOf('/') + 1) + "$appName-app.zip" }
    if ($ZipUrl) {
      $items10 = @($Items | Where-Object { $_ -and $_.Trim() } | ForEach-Object { $_.Trim() } | Select-Object -First 10)
      $manifest = [ordered]@{
        version = [int64]$stamp
        date    = $name      # shown as the version
        note    = $notes[$Note]
        items   = $items10
        app     = [ordered]@{ url = $ZipUrl; size = $zipSize; sha256 = $zipSha }
      }
      $json = $manifest | ConvertTo-Json -Depth 5
      [IO.File]::WriteAllText($jsonPath, $json, (New-Object Text.UTF8Encoding($false)))
      Write-Output "      version.json -> $jsonPath"
      Write-Output "      zip url      -> $ZipUrl"
    } else {
      Remove-Item $jsonPath -Force -ErrorAction SilentlyContinue
      Write-Output "      no -UpdateUrl / -ZipUrl: version.json not written (dev build)"
    }
    Write-Output ("      zip: {0:N1} MB sha256 {1}" -f ($zipSize / 1MB), $zipSha)
  }

  $size = (Get-ChildItem $appDir -Recurse -File | Measure-Object -Property Length -Sum).Sum
  Write-Output ""
  Write-Output "DONE: $appDir"
  Write-Output ("size: {0:N0} MB   build: $stamp" -f ($size / 1MB))
  if ($Publish) {
    Publish-Dist
  } elseif (-not $NoZip) {
    Write-Output "Not published. To publish this build: -Repo owner/name -PublishOnly"
  }
} finally {
  Pop-Location
  [IO.File]::WriteAllBytes($versionPy, $origBytes)
  Remove-Item $helperPy -Force -ErrorAction SilentlyContinue
}
