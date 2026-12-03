"""Build the static GitHub Pages site from public repository files."""
import json
import re
import shutil
import sys
from pathlib import Path

prototype = Path(__file__).resolve().parent
root = prototype.parent
app = root / "brs"
destination = Path(sys.argv[1]).resolve()
destination.mkdir(parents=True, exist_ok=True)


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


config = read(prototype / "models/classifier.json")
records = {r["class_label"]: r for r in read(app / "catalogue_combined634.json")["records"]}
assert set(records) == set(config["classes"])
updates = read(app / "research/maldives_catalogue_update.json")
photos = read(app / "guide_photos.json")
rows = []
for index, label in enumerate(config["classes"]):
    record = dict(records[label], id=index)
    update = updates.get(label, {})
    record.update(update.get("name", {}))
    for field in ("location", "ebird"):
        if update.get(field):
            record["maldives_" + field + "_evidence"] = update[field]
    if update.get("location_not_found"):
        record["maldives_location_not_found"] = True
    photo = photos.get(label)
    if photo and photo["scientific_name"] == record["scientific_name"]:
        record["photo"] = {key: "." + value if isinstance(value, str) and value.startswith("/static/") else value
                           for key, value in photo.items()}
    rows.append(record)
(destination / "catalogue.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")

html = (app / "templates/index.html").read_text(encoding="utf-8")
html = html.replace("/static/", "./static/").replace("{{ species_count }}", str(len(rows)))
html = html.replace("Bird Recognition System (BRS)", "Bird Recognition System (BRS-2)")
html = html.replace("<span>BRS<small>", "<span>BRS-2<small>").replace("Local prototype", "Browser prototype")
html = html.replace("Photos stay on this server", "Photos stay on your device")
html = html.replace("Photos are processed on the host computer. Resized images are held in memory for up to 30 minutes, subject to capacity, and are removed when you change or clear a photo. GPS metadata is discarded. Restarting the app clears all photos.",
                    "Photos are processed in your browser. The preview stays in memory until you change or clear it, or leave the page.")
html = re.sub(r'<button id="(?:creator|export|logout)-button"[^>]*>.*?</button>', "", html)
html = re.sub(r'<dialog id="(?:login|edit)-dialog".*?</dialog>', "", html, flags=re.S)
html = html.replace('<script defer src="./static/app.js',
    '<script defer src="https://cdn.jsdelivr.net/npm/onnxruntime-web@1.22.0/dist/ort.wasm.min.js"></script>'
    '<script defer src="./browser.js"></script><script defer src="./static/app.js')
(destination / "index.html").write_text(html, encoding="utf-8")
shutil.copytree(app / "static", destination / "static", dirs_exist_ok=True)
js_path = destination / "static/app.js"
js = js_path.read_text(encoding="utf-8").replace("'/static/", "'./static/")
js = re.sub(r"async function api\(.*?\n\}", "const api = browserBRS;", js, count=1, flags=re.S)
js = re.sub(r"async function refreshSession\(.*?\n\}", "", js, count=1, flags=re.S)
js = re.sub(r"function openEditor\(.*?(?=document.querySelectorAll\('\[data-close\]'\))", "", js, count=1, flags=re.S)
js = re.sub(r"(?m)^    if\(state.owner\).*\n", "", js)
js = js.replace("'/api/image/'+data.token", "data.imageUrl")
js = re.sub(r"(?m)^refreshSession\(\).*", "route();", js)
js_path.write_text(js, encoding="utf-8")
shutil.copy2(prototype / "browser.js", destination)
shutil.copytree(prototype / "models", destination / "models", dirs_exist_ok=True)
(destination / ".nojekyll").touch()
