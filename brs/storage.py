"""SQLite metadata is independent of model checkpoints and never rewrites them."""
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import bootstrap
from common import read_json
from review_policy import decorate

HERE = Path(__file__).resolve().parent
EDIT_FIELDS = {"english_name", "scientific_name", "scientific_status", "dhivehi_name",
               "dhivehi_latin", "distribution", "maldives_status", "gbif_taxon_key", "sources", "notes"}


@contextmanager
def connect(path):
    db = sqlite3.connect(path, timeout=20)
    db.row_factory = sqlite3.Row
    try:
        with db:
            yield db
    finally:
        db.close()


def initialize(path, profile="legacy525"):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with connect(path) as db:
        db.execute("CREATE TABLE IF NOT EXISTS species (id INTEGER PRIMARY KEY, class_label TEXT UNIQUE NOT NULL, data TEXT NOT NULL, updated_at TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS edits (id INTEGER PRIMARY KEY, species_id INTEGER, previous_data TEXT, new_data TEXT, edited_at TEXT)")
        combined = profile == "combined634"
        if combined:
            from combined_model import classes
            labels = classes()
        else:
            labels = read_json(bootstrap.LEGACY_PROJECT / "data/classes.json")
        seed_path = HERE / ("catalogue_combined634.json" if combined else "catalogue_seed.json")
        seed = read_json(seed_path) if seed_path.exists() else []
        if isinstance(seed, dict):
            seed = seed.get("records", list(seed.values()))
        lookup = {row.get("class_label", row.get("dataset_label")): row for row in seed}
        review_path = HERE / "research/maldives_catalogue_update.json"
        maldives_review = read_json(review_path) if combined and review_path.exists() else {}
        if combined and [row["class_label"] for row in seed] != labels:
            raise RuntimeError("Combined species catalogue does not match DINOv3 output order.")
        stored = db.execute("SELECT id,class_label FROM species ORDER BY id").fetchall()
        if stored and [(row["id"], row["class_label"]) for row in stored] != list(enumerate(labels)):
            raise RuntimeError("This species database belongs to a different model mapping.")
        for index, label in enumerate(labels):
            data = dict(english_name=label.title(), scientific_name="", scientific_status="needs_review",
                        dhivehi_name="", dhivehi_latin="", distribution="", maldives_status="Not yet reviewed",
                        gbif_taxon_key=None, sources=[], notes="")
            data.update({k:v for k,v in lookup.get(label, {}).items() if k in EDIT_FIELDS or k in {"identity_scope", "distribution_status", "range_reference", "maldives_evidence_status", "metadata_reviewed_on", "dhivehi_status", "gbif_status", "gbif_query_name", "gbif_col_key", "gbif_world_count", "gbif_maldives_count"}})
            update = maldives_review.get(label, {})
            if update.get("name"):
                data.update(update["name"])
            if update.get("location"):
                data["maldives_location_evidence"] = update["location"]
            if update.get("ebird"):
                data["maldives_ebird_evidence"] = update["ebird"]
            if update.get("location_not_found"):
                data["maldives_location_not_found"] = True
            db.execute(
                "INSERT INTO species(id,class_label,data) VALUES(?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET data=excluded.data WHERE species.updated_at IS NULL AND ?",
                (index,label,json.dumps(data,ensure_ascii=False),combined),
            )


def unpack(row):
    return decorate(dict(id=row["id"], class_label=row["class_label"], updated_at=row["updated_at"], **json.loads(row["data"])))


def get_record(path, index):
    with connect(path) as db:
        row = db.execute("SELECT * FROM species WHERE id=?",(index,)).fetchone()
    return unpack(row) if row else None


def all_records(path):
    with connect(path) as db:
        return [unpack(row) for row in db.execute("SELECT * FROM species ORDER BY id")]


def update_record(path, index, changes):
    with connect(path) as db:
        row = db.execute("SELECT * FROM species WHERE id=?", (index,)).fetchone()
        if not row:
            raise ValueError("Species not found")
        data = json.loads(row["data"])
        if "scientific_name" in changes and changes["scientific_name"] != data.get("scientific_name"):
            # Geography for the former identity must not silently follow a new name.
            for field in ("distribution", "maldives_status", "gbif_taxon_key"):
                if field not in changes or changes[field] == data.get(field):
                    changes[field] = None if field == "gbif_taxon_key" else ""
            data.pop("range_reference", None)
            data.pop("maldives_location_evidence", None)
            data.pop("maldives_ebird_evidence", None)
            data.pop("maldives_location_not_found", None)
            data["distribution_status"] = "creator_review" if changes.get("distribution") else "not_confirmed"
            data["maldives_evidence_status"] = "unknown"
            data["identity_scope"] = "domestic_breed" if data.get("identity_scope") == "domestic_breed" else ("subspecies" if len(changes["scientific_name"].split()) == 3 else "species")
        if any(field in changes and changes[field] != data.get(field) for field in ("scientific_name", "gbif_taxon_key")):
            for field in ("gbif_status", "gbif_query_name", "gbif_col_key", "gbif_world_count", "gbif_maldives_count"):
                data.pop(field, None)
        if any(field in changes and changes[field] != data.get(field) for field in ("scientific_name", "dhivehi_name", "dhivehi_latin")):
            data.pop("dhivehi_review", None)
        data.update({k:v for k,v in changes.items() if k in EDIT_FIELDS})
        now = datetime.now(timezone.utc).isoformat()
        encoded = json.dumps(data,ensure_ascii=False)
        db.execute("INSERT INTO edits(species_id,previous_data,new_data,edited_at) VALUES(?,?,?,?)",(index,row["data"],encoded,now))
        db.execute("UPDATE species SET data=?,updated_at=? WHERE id=?",(encoded,now,index))
    return get_record(path,index)
