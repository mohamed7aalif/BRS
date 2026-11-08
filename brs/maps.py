"""Cached GBIF observations, never inferred photo locations or complete ranges."""
import json
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

COL_CHECKLIST = "7ddf754f-d193-4cc9-b351-99906754a03b"


def fetch_json(url):
    request = Request(url, headers={"User-Agent": "Bird525LocalPrototype/1.0 (educational bird recognition)", "Accept": "application/json"})
    with urlopen(request, timeout=15) as response:
        return json.load(response)


def sightings(record, country, cache_dir):
    if record.get('review_status'):
        return {"points": [], "source": "GBIF", "message": "This training class has no confirmed single-species identity. A species map would be misleading."}
    if record.get("scientific_status") != "verified" or not record.get("scientific_name"):
        return {"points": [], "message": "A verified scientific identity is needed before displaying sightings.", "source": "GBIF"}
    if record.get("identity_scope") == "domestic_breed":
        return {"points": [], "source": "GBIF", "message": "Domestic breeds have no unique natural wild range. Parent-species records cannot establish breed locations."}
    if record.get("gbif_status") == "taxon_match_review":
        return {"points": [], "source": "GBIF", "message": "The GBIF taxon mapping is under review because the available name or species grouping differs."}
    cache_dir.mkdir(parents=True,exist_ok=True)
    cache=cache_dir/f"scope4_{record['id']}_{country}.json"
    query_name = record.get("gbif_query_name") or record["scientific_name"]
    col_key = record.get("gbif_col_key")
    if cache.exists() and time.time()-cache.stat().st_mtime < 86400:
        existing=json.loads(cache.read_text(encoding="utf-8"))
        if existing.get("scientific_name")==record["scientific_name"] and existing.get("configured_taxon_key")==record.get("gbif_taxon_key") and existing.get("query_name")==query_name and existing.get("col_key")==col_key:
            return existing
    expected_rank="SUBSPECIES" if record.get("identity_scope")=="subspecies" else "SPECIES"
    if col_key:
        query = urlencode({"scientificName": query_name, "class": "Aves", "strict": "true", "checklistKey": COL_CHECKLIST})
        match = fetch_json("https://api.gbif.org/v2/species/match?" + query)
        usage = match.get("usage", {})
        bird = any(t.get("name") == "Aves" and t.get("rank") == "CLASS" for t in match.get("classification", []))
        if not (bird and match.get("diagnostics", {}).get("matchType") == "EXACT" and not match.get("synonym")
                and usage.get("key") == col_key and usage.get("canonicalName") == query_name
                and usage.get("rank") == expected_rank and usage.get("status") == "ACCEPTED"):
            return {"points": [], "source": "GBIF", "message": "The reviewed Catalogue of Life match has changed. Creator review is required."}
        key = col_key
    else:
        query=urlencode({"name":query_name,"class":"Aves","strict":"true"})
        match=fetch_json("https://api.gbif.org/v1/species/match?"+query)
        if match.get("matchType")!="EXACT" or match.get("class")!="Aves" or match.get("rank")!=expected_rank:
            return {"points":[],"message":"GBIF could not match this exact scientific identity and rank. Creator review is required.","source":"GBIF"}
        if "gbif_status" in record and (match.get("canonicalName") != query_name or match.get("acceptedUsageKey")):
            return {"points": [], "source": "GBIF", "message": "GBIF changed the reviewed species mapping. The record needs a fresh taxonomic check."}
        key=match.get("acceptedUsageKey") or match.get("usageKey")
        if match.get("acceptedUsageKey") and expected_rank=="SUBSPECIES":
            accepted=fetch_json("https://api.gbif.org/v1/species/"+str(key))
            if accepted.get("rank")!=expected_rank or accepted.get("class")!="Aves":
                return {"points":[],"source":"GBIF","message":"The provider broadens this subspecies to another rank. Creator review is required."}
        if record.get("gbif_taxon_key") and record["gbif_taxon_key"] != key:
            return {"points":[],"source":"GBIF","message":"The configured taxon key differs from the scientific-name match. Creator review is required."}
    query={"taxonKey":key,"hasCoordinate":"true","hasGeospatialIssue":"false","occurrenceStatus":"PRESENT","limit":300}
    if col_key:
        query["checklistKey"] = COL_CHECKLIST
    if country=="MV":query["country"]="MV"
    result=fetch_json("https://api.gbif.org/v1/occurrence/search?"+urlencode(query))
    points=[]
    for row in result.get("results",[]):
        lat,lon=row.get("decimalLatitude"),row.get("decimalLongitude")
        if isinstance(lat,(int,float)) and isinstance(lon,(int,float)) and -90<=lat<=90 and -180<=lon<=180:
            points.append({"lat":lat,"lon":lon,"year":row.get("year"),"country":row.get("country",""),"key":row["key"],
                           "dataset_key":row.get("datasetKey"),"license":row.get("license",""),
                           "attribution":row.get("rightsHolder") or row.get("institutionCode") or "See GBIF record"})
    payload={"points":points,"source":"GBIF","taxon_key":key,"total_records":result.get("count",0),
             "scientific_name":record["scientific_name"],"configured_taxon_key":record.get("gbif_taxon_key"),
             "query_name":query_name,"col_key":col_key,
             "retrieved_at":time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime()),
             "source_url": "https://www.gbif.org/occurrence/search?"+urlencode({"taxon_key":key,"has_coordinate":"true","has_geospatial_issue":"false","occurrence_status":"PRESENT", **({"country":"MV"} if country=="MV" else {})}),
             "message":"A sample of published location records, including possible historical, introduced or captive individuals. These are not native-range boundaries or photo locations. No records does not mean absence."}
    cache.write_text(json.dumps(payload),encoding="utf-8")
    return payload
