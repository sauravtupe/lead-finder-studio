$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$python = '..\.pack\Scripts\python.exe'
$extension = "$HOME\.duckdb\extensions\v2.0.1\windows_amd64\httpfs.duckdb_extension"
if (!(Test-Path $extension)) { & $python -c "import duckdb;duckdb.execute('install httpfs from core')" }
& $python -m PyInstaller --noconfirm --onedir --windowed --name LeadFinder --collect-data pycountry --collect-all osmium --collect-all duckdb --hidden-import _duckdb --add-binary "$extension;." --add-data "GUIDE.md;." --add-data "states.json;." main.py *> build.log
if ($LASTEXITCODE) {Get-Content build.log -Tail 20; throw 'Packaging failed'}
& $python -c "import shutil;shutil.make_archive('LeadFinder','zip','dist/LeadFinder')"
& C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe /nologo /target:winexe /out:Setup.exe /reference:System.IO.Compression.dll /reference:System.IO.Compression.FileSystem.dll /resource:LeadFinder.zip,payload setup.cs
if ($LASTEXITCODE) {throw 'Installer failed'}

