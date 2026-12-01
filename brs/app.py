"""Responsive local bird recognition app with creator-only species editing."""
import argparse
import functools
import io
import json
import math
import re
import secrets
import socket
import threading
import time
import warnings
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlparse

import bootstrap
from flask import Flask, jsonify, render_template, request, send_file, session
from PIL import Image, ImageOps, UnidentifiedImageError
from werkzeug.exceptions import HTTPException
from werkzeug.security import check_password_hash

from inference import DEFAULT_CHECKPOINT, Recognizer, analyze_crop, crop_box
from maps import sightings
from storage import EDIT_FIELDS, all_records, get_record, initialize, update_record

HERE=Path(__file__).resolve().parent
Image.MAX_IMAGE_PIXELS=24_000_000


def create_app(runtime=None, recognizer=None, testing=False):
    runtime=Path(runtime or HERE/".runtime")
    runtime.mkdir(parents=True,exist_ok=True)
    owner_path=runtime/"owner.json"
    owner=json.loads(owner_path.read_text()) if owner_path.exists() else {}
    app=Flask(__name__)
    app.config.update(SECRET_KEY=owner.get("secret_key",secrets.token_hex(32)),MAX_CONTENT_LENGTH=12*1024*1024,
                      SESSION_COOKIE_HTTPONLY=True,SESSION_COOKIE_SAMESITE="Strict",SESSION_COOKIE_NAME="bird525_session",
                      PERMANENT_SESSION_LIFETIME=timedelta(hours=2),TESTING=testing,TEMPLATES_AUTO_RELOAD=True)
    engine=recognizer or Recognizer()
    profile=getattr(engine,"catalogue_profile","legacy525")
    combined=profile=="combined634"
    database=runtime/("species_combined634.sqlite3" if combined else "species.sqlite3")
    initialize(database,profile)
    uploads={}
    upload_lock=threading.Lock()
    inference_slot=threading.BoundedSemaphore(1)
    rate_lock=threading.Lock()
    attempts={}
    request_rates={}
    species_cache={"rows":all_records(database)}
    photo_path=HERE/"guide_photos.json"
    guide_photos=json.loads(photo_path.read_text(encoding="utf-8")) if photo_path.exists() else {}

    def with_photo(record):
        record=dict(record)
        photo=guide_photos.get(record["class_label"])
        # A creator's identity correction must not inherit the old identity's photo.
        if photo and photo.get("scientific_name")==record.get("scientific_name"):
            record["photo"]=photo
        return record

    def local_creator_request():
        return testing or (
            request.remote_addr in {"127.0.0.1", "::1"}
            and urlparse(request.host_url).hostname in {"localhost", "127.0.0.1", "::1"}
            and not request.headers.get("CF-Connecting-IP")
        )

    def owner_only(function):
        @functools.wraps(function)
        def wrapped(*args,**kwargs):
            if not session.get("owner"):
                return jsonify(error="Creator sign-in is required."),401
            if not local_creator_request():
                return jsonify(error="Creator editing is only available on the host computer at localhost."),403
            return function(*args,**kwargs)
        return wrapped

    def limited():
        now=time.time();ip=request.remote_addr or "unknown"
        with rate_lock:
            for key in list(request_rates):
                request_rates[key]=[v for v in request_rates[key] if now-v<60]
                if not request_rates[key]:request_rates.pop(key)
            times=request_rates.setdefault(ip,[])
            if len(times)>=20:return True
            times.append(now)
        return False

    def get_upload(token):
        if not isinstance(token,str):return None
        with upload_lock:
            for key in list(uploads):
                if time.time()-uploads[key]["created"]>1800:uploads.pop(key)
            item=uploads.get(token)
            if not item or item["session"]!=session.get("visitor"):
                return None
            return item

    @app.before_request
    def protect_writes():
        if "visitor" not in session:
            session["visitor"]=secrets.token_urlsafe(24)
            session["csrf"]=secrets.token_urlsafe(32)
        if request.method in {"POST","PUT","PATCH","DELETE"}:
            token=request.headers.get("X-CSRF-Token","")
            if not secrets.compare_digest(token,session.get("csrf","")):
                return jsonify(error="Session expired. Refresh the page and try again."),403
            origin=request.headers.get("Origin")
            expected_origin=request.host_url.rstrip("/")
            if request.host == app.config.get("TUNNEL_HOST"):
                expected_origin=f"https://{request.host}"
            if origin and origin.rstrip("/")!=expected_origin:
                return jsonify(error="Cross-site requests are not allowed."),403

    @app.after_request
    def security_headers(response):
        response.headers["X-Content-Type-Options"]="nosniff"
        response.headers["X-Frame-Options"]="DENY"
        response.headers["Referrer-Policy"]="strict-origin-when-cross-origin"
        response.headers["Content-Security-Policy"]="default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https://tile.openstreetmap.org; connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'"
        if request.path.startswith("/api/"):response.headers["Cache-Control"]="no-store"
        return response

    @app.errorhandler(HTTPException)
    def http_error(error):
        message="Image is too large. Use a file smaller than 12 MB." if error.code==413 else error.description
        return jsonify(error=message),error.code

    @app.errorhandler(Exception)
    def unexpected(error):
        app.logger.exception("Request failed")
        return jsonify(error="The request could not be completed. Check the server terminal or try a smaller image."),500

    @app.get("/")
    def index():
        return render_template("index.html", combined=combined, species_count=634 if combined else 524)

    @app.get("/api/session")
    def info():
        return jsonify(csrf=session["csrf"],owner=bool(session.get("owner")),owner_configured=bool(owner),
                       classes=len(species_cache["rows"]),upload_limit_mb=12,confidence_threshold=0.70,
                       notice="Confidence thresholds are provisional and need independent validation.")

    @app.post("/api/login")
    def login():
        # Creator access is restricted to this computer, even when recognition is shared over LAN.
        if not local_creator_request():
            return jsonify(error="Creator sign-in is only available on the host computer at localhost."),403
        if not owner:return jsonify(error="Creator account is not configured. Run python setup_app.py --set-password on the host computer."),503
        data=request.get_json(silent=True) or {}
        password=data.get("password","")
        if not isinstance(password,str) or len(password)>256:return jsonify(error="Invalid password."),400
        ip=request.remote_addr or "unknown";now=time.time()
        with rate_lock:
            history=[t for t in attempts.get(ip,[]) if now-t<900]
            if len(history)>=6:return jsonify(error="Too many attempts. Wait 15 minutes."),429
            history.append(now);attempts[ip]=history
        if not check_password_hash(owner["password_hash"],password):return jsonify(error="Incorrect password."),401
        session.clear();session.update(owner=True,visitor=secrets.token_urlsafe(24),csrf=secrets.token_urlsafe(32))
        session.permanent=True
        with rate_lock:attempts.pop(ip,None)
        return jsonify(ok=True,csrf=session["csrf"])

    @app.post("/api/logout")
    def logout():
        session.clear()
        return jsonify(ok=True)

    @app.get("/api/species")
    def catalogue():
        query=request.args.get("q","").casefold()[:100]
        rows=[r for r in all_records(database) if r['class_label'] != 'LOONEY BIRDS']
        if request.args.get('region') == 'MV':
            rows = [record for record in rows if record.get('maldives_evidence_status') == 'recorded']
        results=[r for r in rows if not query or query in " ".join(str(r.get(k) or "") for k in ("class_label","english_name","scientific_name","dhivehi_name","dhivehi_latin")).casefold()]
        return jsonify(records=[with_photo(record) for record in results],total=len(rows))

    @app.get("/api/species/<int:index>")
    def species(index):
        record=get_record(database,index)
        if not record or record['class_label'] == 'LOONEY BIRDS':return jsonify(error="Species not found."),404
        return jsonify(with_photo(record))

    @app.put("/api/species/<int:index>")
    @owner_only
    def edit_species(index):
        if not get_record(database,index):return jsonify(error="Species not found."),404
        data=request.get_json(silent=True)
        if not isinstance(data,dict) or set(data)-EDIT_FIELDS:return jsonify(error="Unrecognized species fields."),400
        for key,value in data.items():
            if key not in {"sources","gbif_taxon_key"} and (not isinstance(value,str) or len(value)>5000):
                return jsonify(error=f"Invalid field: {key}"),400
        if "scientific_status" in data and data["scientific_status"] not in {"verified","needs_review"}:
            return jsonify(error="Choose verified or needs_review."),400
        key=data.get("gbif_taxon_key")
        if key is not None and (type(key) is not int or key<=0):return jsonify(error="GBIF key must be a positive integer or empty."),400
        if "sources" in data:
            if not isinstance(data["sources"],list) or len(data["sources"])>20:return jsonify(error="Use up to 20 sources."),400
            for source in data["sources"]:
                if not isinstance(source,dict) or set(source)!={"title","url"} or not all(isinstance(v,str) and len(v)<=2000 for v in source.values()):
                    return jsonify(error="Each source needs a title and URL."),400
                parsed=urlparse(source["url"])
                if parsed.scheme!="https" or not parsed.hostname or parsed.username or parsed.password:return jsonify(error="Source links must be valid HTTPS URLs."),400
        result=update_record(database,index,data)
        species_cache["rows"]=all_records(database)
        return jsonify(result)

    @app.get("/api/export-species")
    @owner_only
    def export():
        payload=json.dumps(all_records(database),indent=2,ensure_ascii=False).encode("utf-8")
        return send_file(io.BytesIO(payload),mimetype="application/json",as_attachment=True,download_name="species-information.json")

    @app.post("/api/upload")
    def upload():
        if limited():return jsonify(error="Please wait a moment before trying again."),429
        if request.mimetype not in {"image/jpeg","image/png","image/webp"}:return jsonify(error="Please upload a JPEG, PNG, or WebP image."),400
        if not inference_slot.acquire(blocking=False):return jsonify(error="The recognizer is busy. Please try again shortly."),429
        try:
            raw=request.get_data()
            if not raw:return jsonify(error="Please choose an image."),400
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("error",Image.DecompressionBombWarning)
                    with Image.open(io.BytesIO(raw)) as original:
                        if original.format not in {"JPEG","PNG","WEBP"} or getattr(original,"n_frames",1)!=1:
                            return jsonify(error="Use a still JPEG, PNG, or WebP photo."),400
                        image=ImageOps.exif_transpose(original).convert("RGB")
                        image.load()
                if min(image.size)<48:return jsonify(error="This image is too small. Try a larger photo."),400
                image.thumbnail((1800,1800))
            except (UnidentifiedImageError,OSError,ValueError,Image.DecompressionBombError,Image.DecompressionBombWarning):
                return jsonify(error="This file cannot be read safely as a photo. Use a smaller JPEG, PNG, or WebP image."),400
            try:boxes=engine.detect(image)
            except RuntimeError as exc:
                app.logger.warning("Detector unavailable: %s",exc)
                return jsonify(error="The bird detector is unavailable. Check the server setup and detector download."),503
            token=secrets.token_urlsafe(24)
            buffer=io.BytesIO();image.save(buffer,format="JPEG",quality=92)
            with upload_lock:
                for expired in list(uploads):
                    if time.time()-uploads[expired]["created"]>1800:uploads.pop(expired)
                # Session-isolated, bounded volatile storage: no uploaded files saved on disk.
                if len(uploads)>=16:
                    oldest=min(uploads,key=lambda key:uploads[key]["created"]);uploads.pop(oldest)
                uploads[token]={"session":session["visitor"],"created":time.time(),"image":image,"jpeg":buffer.getvalue(),"boxes":boxes}
            return jsonify(token=token,width=image.width,height=image.height,boxes=boxes,
                           ambiguous=len(boxes)>1 and boxes[0]["prominence"]-boxes[1]["prominence"]<0.12,
                           message="Confirm the highlighted bird or choose another." if boxes else "No bird detected. Try a clearer photo or draw a crop around the bird.")
        finally:inference_slot.release()

    @app.get("/api/image/<token>")
    def image(token):
        item=get_upload(token)
        if not item:return jsonify(error="Photo session expired. Please upload the image again."),404
        response=send_file(io.BytesIO(item["jpeg"]),mimetype="image/jpeg")
        response.headers["Cache-Control"]="no-store"
        return response

    @app.delete("/api/image/<token>")
    def delete_image(token):
        if get_upload(token):
            with upload_lock:uploads.pop(token,None)
        return jsonify(ok=True)

    @app.post("/api/recognize")
    def recognize():
        if limited():return jsonify(error="Please wait before making another request."),429
        data=request.get_json(silent=True) or {}
        item=get_upload(data.get("token",""))
        if not item:return jsonify(error="Photo session expired. Please upload it again."),404
        try:crop=crop_box(item["image"],data.get("box"),padding=0)
        except ValueError as exc:return jsonify(error=str(exc)),400
        if not inference_slot.acquire(blocking=False):return jsonify(error="The recognizer is busy. Please try again shortly."),429
        try:
            # Manual cropping cannot bypass bird detection. Evaluation uses this same path.
            result=analyze_crop(engine,crop)
            for prediction in result["predictions"]:prediction["species"]=get_record(database,prediction["id"])
            return jsonify(result)
        finally:inference_slot.release()

    @app.get("/api/species/<int:index>/sightings")
    def map_records(index):
        if limited():return jsonify(error="Please wait before requesting another map."),429
        record=get_record(database,index)
        if not record:return jsonify(error="Species not found."),404
        country=request.args.get("country","WORLD")
        if country not in {"MV","WORLD"}:return jsonify(error="Choose Maldives or world."),400
        try:return jsonify(sightings(record,country,runtime/"maps"))
        except Exception:
            app.logger.warning("GBIF unavailable",exc_info=True)
            return jsonify(points=[],source="GBIF",unavailable=True,message="Sightings are temporarily unavailable. The species information remains available; try again when connected to the internet.")

    app.extensions["bird_database"]=database
    return app


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host",default="127.0.0.1",help="Use 0.0.0.0 to allow phone access on your local network")
    parser.add_argument("--port",type=int,default=8000)
    parser.add_argument("--tunnel-host",help="Exact public tunnel hostname, without https://")
    parser.add_argument("--checkpoint",type=Path,default=DEFAULT_CHECKPOINT)
    parser.add_argument("--cpu",action="store_true")
    args=parser.parse_args()
    if args.tunnel_host:
        args.tunnel_host=args.tunnel_host.lower()
        label=r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
        if len(args.tunnel_host)>253 or not re.fullmatch(rf"(?:{label}\.)+[a-z][a-z0-9-]{{0,61}}[a-z0-9]",args.tunnel_host):
            parser.error("--tunnel-host must be a public hostname without a scheme, port, or path")
    from waitress import serve
    app=create_app(recognizer=Recognizer(args.checkpoint,args.cpu))
    # Reject arbitrary Host headers (including DNS rebinding). Only local addresses are supported.
    hosts={"127.0.0.1","localhost","[::1]"}
    try:hosts.update(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:pass
    if args.tunnel_host:
        hosts.add(args.tunnel_host)
    app.config["TRUSTED_HOSTS"]=list(hosts)
    app.config["TUNNEL_HOST"]=args.tunnel_host
    print(f"Bird recognition ready at http://127.0.0.1:{args.port}",flush=True)
    if args.host=="0.0.0.0":
        print("Phone access (same Wi-Fi):",", ".join(f"http://{ip}:{args.port}" for ip in sorted(hosts) if ip not in {"localhost","127.0.0.1","[::1]"}),flush=True)
    print("Creator sign-in is restricted to localhost. Ctrl+C stops the app.",flush=True)
    serve(app,host=args.host,port=args.port,threads=4,max_request_body_size=12*1024*1024,channel_timeout=90)


if __name__=="__main__":main()
