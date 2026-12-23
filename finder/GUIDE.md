# Lead Finder | Windows x64

Setup.exe kholen aur Install confirm karein. Desktop shortcut se app launch karein. Portable version ke liye LeadFinder.zip ko poora extract karke LeadFinder.exe kholen. Local storage %LOCALAPPDATA%\LeadFinder mein hai. App ek samay par ek hi run karti hai.

1. New search mein country, region, optional city, category aur fresh target bharein. Comma se synonyms add kar sakte hain. Location boundary check karein. Overture online Parquet reads karta hai. OpenStreetMap regional download GB mein ho sakta hai. Free disk space check karein. Large state searches mein kaafi RAM, bandwidth aur time lag sakta hai.
2. Import mein CSV ya XLSX choose karein. Sheet, encoding ya delimiter badalne par Preview dabayein. Business Name aur Website ya Email map karein. Sample files synthetic hain. Inhe test karne se local history mein test contacts add honge.
3. Runs mein progress dekhein. Pause aur Stop ongoing network call complete hone par apply ho sakte hain. Resume ke liye wahi input file original location par rakhein. Discovery phir se start ho sakti hai. Saved contacts dobara count nahi honge.
4. Runs mein row select karke Excel ya CSV save karein. CSV mein backups nahi hain. Leads tab mein details milegi. Settings mein suppression list aur database backup rakhein. Restore se newer history replace hogi. Cache clear karne se regional files remove hongi.
5. Public email milna delivery ya outreach ki permission ka proof nahi hai. Source terms aur applicable privacy, marketing aur opt-out requirements check karein. App se koi email send nahi hoti.

## Data and credits
© OpenStreetMap contributors, ODbL https://www.openstreetmap.org/copyright via Geofabrik and Nominatim. Overture Maps Places https://docs.overturemaps.org/guides/places/ . Keep attribution and check redistribution terms before sharing exports. Website contacts belong to their respective publishers. UI design guidance from https://github.com/leonxlnx/taste-skill (local design-taste-frontend 2.5.1). Native Qt adaptation uses a single accent, consistent margins, restrained feedback and actual UI screenshots.

## Rebuild
Windows x64 Python 3.14. From project root run:
```
python -m venv .pack
.pack\Scripts\python -m pip install -r finder\locked.txt
.pack\Scripts\python finder\main.py --self-test finder\test
powershell -File finder\build.ps1
```
Qt for Python Essentials uses dynamically loaded Qt libraries. Preserve their notices and replacement capability. See https://www.qt.io/licensing/open-source-lgpl-obligations . Installer is unsigned. Close running app before updating. To remove, delete the installed application folder under LocalAppData\Programs\LeadFinder and its desktop shortcut. The separate data folder is kept.

Version 1.1 uses approximate US state boundaries from https://github.com/PublicaMundi/MappingAPI (US Census geometry). OpenStreetMap quick search and Overture run concurrently. Large downloads require the optional checkbox. Finance coaches matches coaching terms only.

## Studio 2.0
Matching now includes common singular variants. Coaches requires coaching terms in the business name. Overture matches are cached for 24 hours. First-time regional scans still require a network connection. OpenStreetMap can be unavailable. Published directory contacts are prioritized and may not include every secondary email or social link from the website. Results are not mailbox verified. Resume retries transient site failures. Use Settings to clear the cache if a fresh source download is needed.

## Studio 2.1
Automatic searches use whole words in business names and source classifications. Commas mean any of the listed categories. General Coaches needs explicit coaching evidence in the name. A narrow category such as Financial coaches requires a matching specialty. Broad or ambiguous labels can still miss relevant listings. Imported files are already curated by the user and retain their existing duplicate checks. Previously accepted records remain in history. Resume applies the stricter rules to pending records. Use a new run for fully filtered results.

## Studio 2.2
New searches and imports require Owner Name, Email, Instagram Page and Instagram Follower Count. Business Name is optional. Owner must be explicitly identified. Founder alone is insufficient. An exact published count can be stale. Rounded counts, missing values and estimates do not count. Set your authorized professional Instagram ID and Facebook Graph access token in Settings for this session to try Meta Business Discovery on supported professional accounts. Public pages and imports work without credentials. Access is not guaranteed. Credentials are not stored in the database.
For a wider search enter full state names separated by commas under Additional states. Leave City blank and large downloads off. No expansion happens outside your selected states. If the target cannot be reached, review the Incomplete sheet in Excel, add missing fields from reliable sources and reimport. CSV contains accepted rows only. Legacy runs remain available as email-only history.
