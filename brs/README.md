# Bird Recognition System (BRS)

A responsive local web app using the selected DINOv3 ViT-L/16 augmented MLP checkpoint for the combined 524 and Maldives dataset. It serves 634 model labels and a sourced, editable field guide.

## Start the app

Open PowerShell:

```powershell
cd 'C:\Users\User\Desktop\Bird Recog Project'
.\combined_birds\experiments\dinov3\.venv\Scripts\python.exe brs/app.py
```

Open **http://127.0.0.1:8000** in your browser. Keep the terminal open.
The first upload loads the detector. The first identification loads DINOv3 and checks its local weights and classifier fingerprint.
Stop the server with Ctrl+C. Use `--cpu` if needed.

The default model uses the local DINOv3 export and the selected `augmented_mlp/best.pt`. It achieved 97.42% validation and 97.01% top-1 on the grouped test split. The earlier B3 prototype is available with the explicit legacy checkpoint option.

```powershell
python brs/app.py --checkpoint 'birds525/runs/20261022_003603_289115/best.pt'
```

Run the remaining setup, evaluation and test commands in this guide from the `brs` folder.

Web dependencies have been installed into `.vendor/`, without changing your
existing Python packages. The official Torchvision SSDLite detector is in
`models/`. To recreate these dependencies on this computer:

```powershell
python -m pip install --target .vendor -r requirements-web.txt
python setup_app.py --download-detector
```

The web app reuses the existing PyTorch, Torchvision and Pillow installation.
It uses no paid APIs or API keys. Recognition works offline once weights are
installed. Map observations and base-map tiles require an internet connection.

## Phone access on the same Wi-Fi

```powershell
.\combined_birds\experiments\dinov3\.venv\Scripts\python.exe brs/app.py --host 0.0.0.0
```

The terminal prints local-network URLs such as `http://192.168.1.10:8000`.
Open the printed address on a phone connected to the same Wi-Fi. The computer
must remain awake and running the app. If Windows Firewall asks, allow the app
only on your trusted private network. Do not forward this port on your router.
Some guest Wi-Fi networks isolate devices and will prevent access.

For public HTTPS access, use the [Cloudflare Worker and Quick Tunnel](deploy/cloudflare-worker/README.md). The Worker forwards requests to the laptop, which runs Flask and the model.

## Creator-only information editing

There is **no default password, public registration, or browser account creation**.
Before editing, set your password interactively on the host computer:

```powershell
python setup_app.py --set-password
```

Use at least 12 characters. Password input is hidden. Restart the app afterward.
At `http://127.0.0.1:8000`, click **Creator sign in** in the footer. Open a species
in the field guide, then **Edit this species record**. Public users cannot edit.
Both sign-in and editing are refused from non-loopback network addresses;
phone visitors can identify birds and view species but cannot edit records.

The password is stored as a scrypt hash, with a random session secret, in
`.runtime/owner.json`. Session cookies are signed, HTTP-only, SameSite Strict,
expire after two hours, and writes require a CSRF token. Login attempts are
limited. Keep `.runtime/` private and out of Git. People with access to your
Windows account or the database files can change the app; application login
does not protect against a compromised host computer.

Forgotten password: rerun `python setup_app.py --set-password` and restart.
This rotates the session secret and signs out previous creator sessions.

## Recognition flow

1. Upload a JPEG, PNG, or WebP, up to 12 MB and 24 million pixels. HEIC and
   animated images are not supported; export a still JPEG first.
2. The pretrained COCO detector finds candidate birds. The suggested main bird
   is ranked by size and distance from the center, not guaranteed visibility.
3. Confirm the highlighted bird, choose another box, or draw a manual crop.
   **Auto Crop** restores the first suggestion when available. Coordinate controls offer another way to select a crop.
4. The selected region is checked again for a bird. Manual cropping cannot
   bypass this gate. Multiple prominent birds or very small detections lead
   to a request for a clearer crop/photo instead of a forced identification.
5. The classifier returns up to three species suggestions. Low top confidence or a small top-two
   gap produces an uncertain result, not an unconditional identification.

Bird detector score thresholds are 0.35 for the whole photo and 0.25 for the
selected crop. Species suggestions are considered uncertain below 0.70 top
confidence or a 0.15 top-two margin. **These are provisional choices, not
validated reliability guarantees.** Unsupported species and non-bird objects
can still get confident false predictions. Validate on independent examples
before claiming rejection performance or changing thresholds.

The detector is generic and can miss birds, particularly distant or obscured
ones. It does not determine whether a bird is fully visible. Edge-touching
boxes are flagged as potentially cut off. There is no override that blindly
classifies an unconfirmed non-bird crop.

The DINOv3 test score measures classification on the grouped image split. Independent-photo evaluation measures the complete upload, detection, crop, and identification flow.

## Separate information records

`catalogue_combined634.json` holds the sourced catalogue in exact DINOv3 output order. First startup creates `.runtime/species_combined634.sqlite3`. The existing creator sign-in applies to the new catalogue. The legacy B3 profile uses its original seed and database.

The model label and numeric ID cannot be edited from the interface. Editable
fields include English and scientific names, identity-review status, Thaana name, distribution description, and Status in the Maldives,
GBIF taxon key, sources and review notes. Missing names show unavailable rather
than invented translations. A verified scientific identity is required for maps.

Creator changes are saved with an edit-history entry and do not touch model
weights. **Export species records** downloads the current catalogue as JSON.
Back up `.runtime/species_combined634.sqlite3` and retain the JSON export. Research seed updates refresh rows without creator edits.

## Browse the Field guide

Type an English, scientific, or Dhivehi name to search as you type. Select
**Maldives birds only** to show catalogue entries with recorded Maldives
occurrence evidence. Select **Show all birds** to reset the regional filter.

**Status in the Maldives** displays Breeding resident, Seasonal visitor,
Passage migrant, Rare visitor, Introduced, or Unknown. Checklist presence alone
leaves the category Unknown. To enter a sourced category, use the field of the
same name in the local creator editor and add the evidence under Sources.

## Locations and sources

Species details show verified distribution text if available, plus a sightings
map loaded on request. The server verifies the reviewed scientific name, bird classification, rank and taxon key. Some entries use the newer Catalogue of Life XR taxonomy on GBIF to match the intended species or subspecies.
Only coordinate records without GBIF geospatial issues are requested.
Up to 300 observations are sampled; records are cached locally for one day.
Each marker links to its original GBIF record and licence/attribution information.
The map shows OpenStreetMap attribution. Record density reflects sampling effort,
not bird abundance. These are historical observations, not live positions, a
complete range, or evidence of the uploaded photo's location. No records in the
Maldives does not prove absence there. Internet errors display a graceful message.

Original photo GPS metadata is discarded. Uploaded images are held only in
server memory, for up to 30 minutes, with a capacity of 16 photos across users;
older entries may expire sooner. They are isolated by browser session. Changing
a photo clears the previous entry. Restarting clears all photos. Idle entries are
purged on the next upload/image access after expiry. No uploaded photos are
written to the SQLite database, GBIF, or the research services.

## Independent evaluation — do this after development

First test manually through the interface. Include one clear bird, several birds,
background birds, cut-off birds, blurry photos, empty scenes, non-bird objects,
and birds outside the model's supported labels. Record the intended bird, whether
the suggested box was correct, whether you adjusted it, true species, result and
confidence. Keep a separate final evaluation set untouched while tuning.

For repeatable metrics, copy `independent_photos.example.csv`, replace the example
rows with your actual photos and exact labels from `../birds524_maldives/experiments/dinov3/runs/experiment_01/classes.json`.
Use `__NON_BIRD__` or `__UNKNOWN_BIRD__` for rejection examples. Optional x1/y1/x2/y2
are normalized crop coordinates, between 0 and 1, for the **user-intended bird**.
Leave them all blank to test automatic selection. A similarly prominent second
bird then produces `selection_needed`, rather than silently choosing a target.
Paths can be absolute or relative to the CSV. Do not use training/test dataset
photos as your independent collection.

```powershell
..\combined_birds\experiments\dinov3\.venv\Scripts\python.exe evaluate_photos.py --manifest 'C:\your_photos\independent.csv'
```

This shares the web app's detection, crop checks, thresholds and classifier. It
saves a new `evaluation_<timestamp>/` with predictions and metrics. It reports
known-species end-to-end success, response coverage, accuracy among answered
photos, and false identifications of non-birds/unsupported birds. Errors and
abstentions count as unsuccessful for overall known-species accuracy; accuracy
among answered photos is reported separately so rejection cannot inflate the
headline result. Compare automatic selection against user-confirmed crops to
separate selection failures from classification failures. No training occurs.

## Development checks

```powershell
python -B -m unittest discover -s tests -v
```

These test authentication, CSRF, edit validation/history, session isolation, upload
limits, crop geometry, no-bird gates and the catalogue without running training.
See `VERIFICATION.md` for real-model and browser checks carried out during creation.


## Catalogue evidence and review lists

See [the current catalogue audit](research/CATALOGUE_634_REVIEW.md) for taxonomy, Dhivehi sources, and worldwide and Maldives GBIF coverage. The audit names entries with zero qualifying Maldives records or a Dhivehi spelling still awaiting verification. `research/combined634_coverage.json` contains a row per model label.

The November 2026 name and location follow-up is stored in `research/maldives_catalogue_update.json`. On startup, the combined catalogue applies that review to records that have no creator edits. Stored transliterations remain in the catalogue data. The interface displays Dhivehi names in Thaana. The field guide shows checklist and literature evidence separately from live GBIF maps.

Legacy catalogue and photo-review documentation remains under `research/` and `../birds525/class_review/`.

## Original dataset reference photos

`guide_photos.json` maps the final 634 identities to local reference photos in
`static/guide-photos/`. `ATTRIBUTION.csv` preserves the selected dataset image,
source link, dimensions, credit and recorded rights information. Reference
photographs illustrate source dataset labels; they are not model predictions.
A creator identity correction hides the old photo until its mapping is updated.

The guide uses 186 Maldives-collection images and 448 Birds524 images. Many
Birds524 originals are only 224 x 224 pixels; they cannot provide genuine HD
detail. Proportions are preserved and thumbnails are never upsampled. Original
per-photo redistribution rights for Birds524 have not been independently
verified; source links are supplied without inventing a photographer or licence.

The optional local rebuild tool is `brs/tools/select_dataset_guide_photos.py`.
Run it from the project root using the experiment Python environment. It needs
the datasets locally, writes only reference assets/metadata, and performs no
training. `research/guide_photo_overrides.json` preserves the 26 choices improved
after generic bird-visibility screening. Restart the app after rebuilding.
Lucide SVG icons are bundled with their licence under `static/lib/lucide/`.

## Internet reference-photo upgrade (15 November 2026)

This supersedes the earlier dataset-only field-guide illustrations: 615 entries
now use reviewed internet photo replacements (608 Wikimedia Commons and seven
GBIF/iNaturalist); 19 retain their previous dataset photo. All 634 entries remain
illustrated. `research/guide_photo_internet_upgrade.json` lists the retained
entries. No model, training split or accuracy figure changed.

Larger images and 480px previews are in `static/guide-photos/hd/`. Clicking the
detail photo opens its larger image. Photographer credits and licences appear
in the caption; `PHOTO_CREDITS.html` records adaptation details separately.
Original image files remain untouched. The previous manifest and review evidence
are in `output/field_guide_photo_upgrade_20261115/` on the creator's computer.

The resumable collector is `brs/tools/upgrade_guide_photos.py`; it downloads only
explicitly reusable media and checks source identity labels, dimensions, detail,
exposure and generic bird visibility. Review its contact sheets before using
`--apply`. `--retry-retained` tries additional searches and previously reviewed
catalogue synonyms; it still requires visual review. Rejected source URLs are
recorded in `research/guide_photo_source_exclusions.json`. These checks are not
independent expert re-identification of all species. Do not use this reference
collection as an independent evaluation set without checking overlap first.
