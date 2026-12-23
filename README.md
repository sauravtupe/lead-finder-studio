# Lead Finder Studio 2.2

[**Download Setup.exe for Windows x64**](https://github.com/sauravtupe/lead-finder-studio/releases/download/v2.2.0/Setup.exe) · [Release and SHA-256 checksum](https://github.com/sauravtupe/lead-finder-studio/releases/tag/v2.2.0)

## Install on Windows

1. Download Setup.exe from the link above. The green Code button downloads source files only.
2. Close any existing Lead Finder window. The installer is unsigned. Check the release checksum with PowerShell before running it.
3. Open Setup.exe and confirm installation. Start **Lead Finder** from the desktop shortcut. No Python installation is needed.

From the download folder, check the installer with PowerShell.

```powershell
Get-FileHash .\Setup.exe -Algorithm SHA256
```

## First search

Choose a country, region and category. Enter the number of complete leads you want. Additional regions are optional. Run history stays on this PC. Export to CSV for accepted contacts or Excel to review missing fields too.

Complete records require an owner name, email, Instagram profile and exact follower count. Business name is optional. Availability varies by source. A search may finish below target. Published contacts are not verified mailboxes. For supported Instagram accounts, use your own authorized Meta credentials in Settings. Do not share tokens.

[User guide, build instructions and removal](finder/GUIDE.md) · [Sample import](finder/sample-complete.csv)

## Source layout

- **finder/** contains the desktop app, tests, dependency pins and installer source. Use the build instructions in the guide from the root of this repository.
- **app.py**, **email_scraper.py**, **scraper.py** and **static/** provide the original local web and CLI utilities. See [web guide](WEB.md). Keep the legacy utilities local and use trusted inputs.
- **Chrom_Extention/** contains the original separate browser extension. It is not installed by Setup.exe. Use only where permitted by the source terms.

## Third-party software and data

See [dependency notices](notices/) and [pinned packages](finder/locked.txt). Qt for Python uses dynamically loaded shared libraries. [Qt for Python source](https://code.qt.io/cgit/pyside/pyside-setup.git/) and [Qt source releases](https://download.qt.io/archive/qt/) are available upstream. US state geometry comes from [PublicaMundi](https://github.com/PublicaMundi/MappingAPI). Search sources include [Overture Places](https://docs.overturemaps.org/guides/places/) and [OpenStreetMap contributors](https://www.openstreetmap.org/copyright). Observe source licensing, privacy and outreach rules. No personal lead databases ship with this repository.
