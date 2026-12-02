import httpx
import pytest
from pulse.ingest import crossref, edgar, feed, gdelt, Record

@pytest.mark.parametrize("recovers", [True, False])
def test_gdelt_retries_timeout_once(monkeypatch, recovers):
    attempts = []
    monkeypatch.setattr("pulse.ingest.time.sleep", lambda seconds: None)
    def reply(request):
        attempts.append(request.url)
        if recovers and len(attempts) == 2:
            return httpx.Response(200, json={"articles": []})
        raise httpx.ConnectTimeout("TLS handshake timed out", request=request)
    with httpx.Client(transport=httpx.MockTransport(reply)) as client:
        if recovers:
            assert list(gdelt(client, "earnings")) == []
        else:
            with pytest.raises(ValueError, match="two attempts"):
                list(gdelt(client, "earnings"))
    assert len(attempts) == 2 and attempts[0] == attempts[1]

def test_four_documented_source_formats(monkeypatch):
    monkeypatch.setenv("SEC_USER_AGENT","Test contact test@example.org")
    def reply(request):
        host=request.url.host
        if host=="api.gdeltproject.org":
            return httpx.Response(200,json={"articles":[{"title":"Fixture","url":"https://example.org/article","seendate":"20240102T030405Z","domain":"example.org"}]})
        if host=="api.crossref.org":
            return httpx.Response(200,json={"message":{"items":[{"title":["Fixture paper"],"URL":"https://example.org/paper","published":{"date-parts":[[2024,1,2]]}}]}})
        if host=="data.sec.gov":
            assert request.headers["User-Agent"].endswith("test@example.org")
            return httpx.Response(200,json={"name":"Fixture company","filings":{"recent":{"form":["10-K"],"filingDate":["2024-01-02"],"accessionNumber":["00001-24-001"],"primaryDocument":["fixture.htm"]}}})
        return httpx.Response(200,text="<feed xmlns='http://www.w3.org/2005/Atom'><entry><title>Press release</title><link href='/press'/><updated>2024-01-02T12:00:00Z</updated><summary>Test source content.</summary></entry></feed>")
    with httpx.Client(transport=httpx.MockTransport(reply)) as client:
        records = [next(gdelt(client,"research")),next(crossref(client,"research")),
                   next(edgar(client,{"cik":"1"})),next(feed(client,{"url":"https://example.org/feed","kind":"Official Company"}))]
        validated=[Record.model_validate(r) for r in records]
        assert [r.kind for r in validated]==["GDELT","Research/Industry","SEC EDGAR","Official Company"]
        assert validated[0].details["date_basis"]=="GDELT observation time"
        assert str(validated[-1].url)=="https://example.org/press"

