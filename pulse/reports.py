from datetime import timedelta
from io import BytesIO
from xml.sax.saxutils import escape
import httpx
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
from .db import now
from .ingest import timestamp
from .intelligence import generate, matches, trends, verification

def briefing(rows, terms, days=1):
    end = now()
    selected = [r for r in rows if not terms or any(matches(r,t) for t in terms)]
    recent = [r for r in selected if end-timedelta(days=days)<=timestamp(r["date"])<=end]
    ranked = sorted(recent,key=lambda r:(bool(r["events"]),r["kind"] in ("SEC EDGAR","Official Company"),r["date"]),reverse=True)
    evidence = [dict(r,verification=verification(r,selected)) for r in ranked[:25]]
    try:
        status,claims = generate("Select the most important market developments during this reporting period.",
                                 [r for r in evidence if not r["verification"]["warnings"]])
    except (ValueError, KeyError, IndexError, TypeError, httpx.HTTPError):
        status,claims = "Generation unavailable. Source evidence follows.",[]
    return dict(date=end.date().isoformat(),days=days,terms=terms,status=status,claims=claims,evidence=evidence,trends=trends(selected,days))

def pdf(data):
    out = BytesIO()
    doc = SimpleDocTemplate(out,title="Morning Pulse AI briefing")
    styles = getSampleStyleSheet()
    story = []
    def line(value,style="BodyText"):
        story.append(Paragraph(escape(str(value)),styles[style]))
    line("Morning Pulse AI","Title")
    line(f"{data['days']}-day intelligence briefing | {data['date']}","Heading2")
    line("Watchlist: "+(", ".join(data["terms"]) or "All collected sources"))
    line("Executive summary","Heading2")
    line(data["status"])
    for claim in data["claims"]:
        line(f"{claim['text']} [{claim['id']}]")
    line("Temporal activity","Heading2")
    if not data["trends"]:
        line("No event activity in this period.")
    for t in data["trends"]:
        line(f"{t['topic']}: {t['current']} story clusters, previous period {t['previous']}.")
    line("Developments and evidence","Heading2")
    for r in data["evidence"]:
        line(f"[{r['id']}] {r['title']}","Heading3")
        line(f"{r['source']} | {r['date']} | {r['verification']['status']}")
        line(", ".join(r["events"]) or r["kind"])
        line(r["url"])
        story.append(Spacer(1,6))
    doc.build(story)
    return out.getvalue()

