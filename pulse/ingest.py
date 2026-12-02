import hashlib
import json
import os
import re
import time
from datetime import datetime, timezone
from difflib import SequenceMatcher
from email.utils import parsedate_to_datetime
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlencode, urljoin, urlsplit, urlunsplit, parse_qsl
from xml.etree import ElementTree as ET

import httpx
from bs4 import BeautifulSoup
from pydantic import BaseModel, HttpUrl, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from .db import Cluster, Company, Document, Source, now

ROOT = Path(__file__).resolve().parents[1]
def registry(name):
    return json.loads((ROOT / "config" / (name + ".json")).read_text(encoding="utf-8"))

def clean(value):
    return " ".join(BeautifulSoup(str(value or ""), "html.parser").get_text(" ", strip=True).split())

def timestamp(value):
    if isinstance(value, datetime):
        date = value
    else:
        try:
            date = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            date = parsedate_to_datetime(str(value))
    return date.replace(tzinfo=date.tzinfo or timezone.utc).astimezone(timezone.utc)

class Record(BaseModel):
    title: str
    body: str = ""
    url: HttpUrl
    published: datetime
    host: str
    kind: str
    details: dict = {}

    @field_validator("title", "host")
    @classmethod
    def required(cls, value):
        if not value.strip():
            raise ValueError("Missing title or source")
        return value.strip()

    @field_validator("published", mode="before")
    @classmethod
    def valid_date(cls, value):
        date = timestamp(value)
        if date > now():
            raise ValueError("Future publication date")
        return date

EVENTS = {
    "Acquisition": r"\b(acquir\w*|acquisition|merger)\b",
    "Partnership": r"\b(partner(?:s|ed|ship)?|collaborat\w*)\b",
    "Investment": r"\b(invest(?:ment|s|ed)|funding|raises|fundraising)\b",
    "Product launch": r"\b(launch(?:es|ed)?|unveil\w*)\b",
    "Expansion": r"\b(expand\w*|expansion)\b",
    "Regulatory action": r"\b(regulat\w*|antitrust|sanction\w*)\b",
    "Earnings": r"\b(earnings|quarterly results|10-[kq])\b",
}

@lru_cache(maxsize=2048)
def headline_vector(title):
    from .intelligence import encoder
    return encoder().encode(title, normalize_embeddings=True)

def similar_cluster(title, groups):
    for group in groups:
        if SequenceMatcher(None, title.casefold(), group.title.casefold()).ratio() >= .84:
            return group.id
    if groups and os.getenv("SEMANTIC_CLUSTERING", "1") == "1":
        import numpy as np
        scores = np.asarray([headline_vector(group.title) for group in groups]) @ headline_vector(title)
        best = int(scores.argmax())
        if scores[best] >= .93:
            return groups[best].id
    return None

def store_record(db, raw):
    raw["title"] = clean(raw.get("title"))
    raw["body"] = clean(raw.get("body"))
    rec = Record.model_validate(raw)
    parts = urlsplit(str(rec.url))
    query = [(k,v) for k,v in parse_qsl(parts.query) if not k.lower().startswith("utm_")]
    url = urlunsplit((parts.scheme, parts.netloc.lower(), parts.path.rstrip("/") or "/", urlencode(query), ""))
    digest = hashlib.sha256((rec.body or rec.title).casefold().encode()).hexdigest()
    def tag_existing(document):
        topics = set(document.details.get("sectors", []))
        incoming = set(rec.details.get("sectors", []))
        if incoming - topics:
            document.details = {**document.details, "sectors":sorted(topics | incoming)}

    existing = db.scalar(select(Document).where(Document.url == url))
    if existing:
        tag_existing(existing)
        return False
    source = db.scalar(select(Source).filter_by(host=rec.host.lower(), kind=rec.kind))
    if source is None:
        source = Source(host=rec.host.lower(), kind=rec.kind)
        db.add(source)
        db.flush()
    prior = db.scalars(select(Document).where(Document.digest == digest)).all()
    for document in prior:
        if document.source_id == source.id:
            tag_existing(document)
            return False
    cluster = prior[0].cluster_id if prior else None
    if not cluster:
        groups = db.scalars(select(Cluster).order_by(Cluster.id.desc()).limit(1000)).all()
        cluster = similar_cluster(rec.title, groups)
    if not cluster:
        group = Cluster(title=rec.title)
        db.add(group)
        db.flush()
        cluster = group.id
    content = rec.title + " " + rec.body
    entities = []
    for entity in registry("companies"):
        if any(re.search(r"(?<!\w)" + re.escape(a) + r"(?!\w)", content, re.I) for a in [entity["name"], *entity.get("aliases", [])]):
            entities.append({"name":entity["name"], "type":entity.get("type","Company")})
    positive = len(re.findall(r"\b(growth|gain|gains|surge|profit|outperform)\b",content,re.I))
    negative = len(re.findall(r"\b(loss|losses|decline|slump|cutbacks|underperform)\b",content,re.I))
    db.add(Document(title=rec.title, body=rec.body, url=url, digest=digest, published=rec.published,
                    source_id=source.id, cluster_id=cluster, entities=entities, details=rec.details,
                    events=[k for k,v in EVENTS.items() if re.search(v,content,re.I)],
                    sentiment="Positive" if positive>negative else "Negative" if negative>positive else "Neutral"))
    db.flush()
    return True

def fetch(client, url, **kwargs):
    response = client.get(url, **kwargs)
    response.raise_for_status()
    return response

def gdelt(client, topic):
    params = {"query":topic,"mode":"artlist","format":"json","sort":"datedesc","maxrecords":50}
    for attempt in range(2):
        try:
            data = fetch(client, "https://api.gdeltproject.org/api/v2/doc/doc", params=params).json()
            break
        except httpx.TimeoutException as exc:
            if attempt == 1:
                raise ValueError("Connection timed out after two attempts. Try Refresh Intel again later.") from exc
            time.sleep(5)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code != 429:
                raise
            retry_after = exc.response.headers.get("Retry-After", "")
            wait = f"in {retry_after} seconds" if retry_after.isdecimal() else "later"
            raise ValueError(f"GDELT is rate-limiting requests. Try Refresh Intel again {wait}.") from exc
    for a in data["articles"]:
        yield dict(title=a["title"],url=a["url"],published=a["seendate"],host=a["domain"],kind="GDELT",
                   details={"date_basis":"GDELT observation time","language":a.get("language")})

def crossref(client, topic):
    data = fetch(client,"https://api.crossref.org/works",params={"query":topic,"rows":30,"sort":"published","order":"desc"}).json()
    for a in data["message"]["items"]:
        parts = a.get("published",{}).get("date-parts",[[]])[0]
        if len(parts)!=3 or not a.get("title") or not a.get("URL"):
            continue
        yield dict(title=a["title"][0],body=a.get("abstract",""),url=a["URL"],
                   published=datetime(*parts,tzinfo=timezone.utc),host=a.get("publisher") or "Crossref",
                   kind="Research/Industry",details={"doi":a.get("DOI"),"date_basis":"Publication date"})

def edgar(client, company):
    cik = str(int(company["cik"]))
    identity = os.getenv("SEC_USER_AGENT")
    if not identity:
        raise ValueError("Set SEC_USER_AGENT with a contact address to collect SEC filings.")
    data = fetch(client,f"https://data.sec.gov/submissions/CIK{cik.zfill(10)}.json",headers={"User-Agent":identity}).json()
    filings = data["filings"]["recent"]
    for form, date, accession, doc in list(zip(*(filings[k] for k in ("form","filingDate","accessionNumber","primaryDocument"))))[:40]:
        yield dict(title=f"{data['name']} — {form} filing, {date}",url=f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-','')}/{doc}",
                   published=date,host="sec.gov",kind="SEC EDGAR",details={"cik":cik,"form":form,"date_basis":"Filing date"})

def publisher_host(url):
    parsed = urlsplit(url)
    if parsed.scheme == "https" and parsed.hostname and not parsed.username and not parsed.password and parsed.port in (None,443):
        return parsed.hostname.removeprefix("www.")
    return None

def feed(client, spec):
    response = fetch(client,spec["url"])
    official = spec["kind"] in ("Official Agency", "Official Company")
    publisher = publisher_host(spec["url"])
    if official and (not publisher or publisher_host(str(response.url)) != publisher):
        raise ValueError("Official feed publisher could not be confirmed")
    root = ET.fromstring(response.content)
    for el in root.iter():
        if el.tag.split("}")[-1] not in ("entry","item"):
            continue
        fields = {ch.tag.split("}")[-1]:ch for ch in el}
        def val(key):
            return fields[key].text or "" if key in fields else ""
        link = fields.get("link")
        if link is None:
            continue
        url = urljoin(spec["url"],link.get("href") or val("link"))
        if official and url.startswith("http://"):
            url = "https://" + url[len("http://"):]
        if official and publisher_host(url) != publisher:
            continue
        yield dict(title=val("title"),body=val("description") or val("summary") or val("content"),url=url,
                   published=val("published") or val("pubDate") or val("updated"),host=urlsplit(spec["url"]).hostname,
                   kind=spec["kind"],details={"feed":spec["url"],"date_basis":"Feed timestamp"})

def collect(db, topic):
    results = []
    with httpx.Client(timeout=20,follow_redirects=True) as client:
        jobs = [("GDELT",gdelt(client,topic)),("Crossref",crossref(client,topic))]
        for company in registry("companies"):
            if company.get("type","Company")=="Company":
                db.merge(Company(name=company["name"],aliases=company.get("aliases",[]),cik=company.get("cik")))
            if company.get("cik"):
                jobs.append((company["name"]+" / SEC",edgar(client,company)))
        jobs.extend((s["url"],feed(client,s)) for s in registry("sources"))
        db.commit()
        for name, rows in jobs:
            status = {"source":name,"added":0,"duplicates":0,"skipped":0}
            try:
                for raw in rows:
                    try:
                        with db.begin_nested():
                            added = store_record(db,raw)
                        status["added" if added else "duplicates"] += 1
                    except IntegrityError:
                        status["duplicates"] += 1
                    except (TypeError,ValueError):
                        status["skipped"] += 1
                db.commit()
            except (httpx.HTTPError, ValueError, KeyError, ET.ParseError) as exc:
                db.commit()
                status["error"] = str(exc)
            results.append(status)
    return results

