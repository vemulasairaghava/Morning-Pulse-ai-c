import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";
import sectors from "../config/sectors.json";

type Doc = {
  id: number;
  title: string;
  body: string;
  url: string;
  source: string;
  date: string;
  kind: string;
  cluster: number;
  events: string[];
  entities: { name: string; type: string }[];
  sentiment: string;
  details: { date_basis?: string; sectors?: string[] };
  verification: { status: string; warnings: number[] };
};
type Answer = {
  status: string;
  claims: { text: string; id: number }[];
  evidence: Doc[];
  timeline: Doc[];
  verification: unknown[];
};
type Trend = {
  topic: string;
  current: number;
  previous: number;
  change: number;
};
type Watch = { id: number; term: string };
const domains = [
  ["For You", "", "✧"],
  ...sectors.map(s => [s.name, s.topic, s.icon]),
];
const sections = [
  "Dashboard",
  "RAG Query",
  "Documents",
  "Timeline",
  "Verification",
  "Competitors",
  "Watchlist",
];
const marks = ["▦", "✧", "▤", "◷", "☑", "⇄", "☆"];
const kinds = [
  "All Sources",
  "Official Agency",
  "SEC EDGAR",
  "Official Company",
];
const date = (s: string) =>
  new Date(s).toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
async function api(path: string, body?: unknown, method?: string) {
  const r = await fetch("/api/" + path, {
    method: method || (body === undefined ? "GET" : "POST"),
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!r.ok) {
    const e = await r.json().catch(() => ({}));
    throw Error(
      typeof e.detail === "string"
        ? e.detail
        : "Request failed (" + r.status + ").",
    );
  }
  return r.json();
}
function Entries({
  docs,
  empty = "No documents match this view.",
}: {
  docs: Doc[];
  empty?: string;
}) {
  if (!docs.length)
    return (
      <div className="empty">
        <span>▤</span>
        <p>{empty}</p>
      </div>
    );
  return (
    <div>
      {docs.map((d) => (
        <details key={d.id} className="entry">
          <summary>
            <b>{d.title}</b>
            <small>
              {d.kind} · {d.source} · {date(d.date)}
            </small>
          </summary>
          <p>{d.body || "Only source metadata was collected."}</p>
          <small>
            {d.details.date_basis} · {d.verification.status} · Headline/text
            sentiment: {d.sentiment}
          </small>
          <p>{[...d.events, ...d.entities.map((x) => x.name)].join(" · ")}</p>
          <a href={d.url} target="_blank" rel="noreferrer">
            Open source [{d.id}] ↗
          </a>
        </details>
      ))}
    </div>
  );
}
function App() {
  const [tab, setTab] = useState("Dashboard"),
    [docs, setDocs] = useState<Doc[]>([]),
    [user, setUser] = useState(""),
    [auth, setAuth] = useState(""),
    [busy, setBusy] = useState(false),
    [notice, setNotice] = useState(""),
    [watch, setWatch] = useState<Watch[]>([]),
    [domain, setDomain] = useState(0),
    [query, setQuery] = useState(""),
    [filter, setFilter] = useState(""),
    [kind, setKind] = useState("All Sources"),
    [term, setTerm] = useState(""),
    [topic, setTopic] = useState(""),
    [refresh, setRefresh] = useState(false),
    [k, setK] = useState(5),
    [alpha, setAlpha] = useState(0.5),
    [verify, setVerify] = useState(true),
    [timeline, setTimeline] = useState(true),
    [answer, setAnswer] = useState<Answer | null>(null),
    [trends, setTrends] = useState<Trend[]>([]),
    [a, setA] = useState(""),
    [b, setB] = useState(""),
    [speaking, speak] = useState(false),
    [updates, setUpdates] = useState<Record<string,{updated:string|null;failed:boolean}>>({}),
    [loaded, setLoaded] = useState(false);
  const load = async () => {
    const rows = await api("documents");
    setDocs(rows);
    setLoaded(true);
  };
  useEffect(() => {
    load().catch((e) => setNotice(e.message));
    let active = true;
    let previous = "";
    let timer: ReturnType<typeof setTimeout>;
    async function checkUpdates() {
      try {
        const state = await api("sector-updates");
        if (!active) return;
        const version = JSON.stringify(state);
        if (version !== previous) {
          await load();
          if (!active) return;
          setUpdates(state);
          previous = version;
        }
      } catch (error) {
        if (active && error instanceof Error) setNotice(error.message);
      } finally {
        if (active) timer = setTimeout(checkUpdates, 30000);
      }
    }
    void checkUpdates();
    api("me")
      .then((v) => setUser(v.email))
      .catch(() => {});
    return () => { active = false; clearTimeout(timer); window.speechSynthesis?.cancel(); };
  }, []);
  useEffect(() => {
    if (user)
      api("watchlist")
        .then(setWatch)
        .catch((e) => setNotice(e.message));
    else setWatch([]);
  }, [user]);
  useEffect(() => {
    let live = true;
    api("trends?q=" + encodeURIComponent(domains[domain][1]))
      .then((v) => {
        if (live) setTrends(v);
      })
      .catch((e) => {
        if (live) setNotice(e.message);
      });
    return () => {
      live = false;
    };
  }, [docs, domain]);
  async function act(work: () => Promise<void>) {
    setBusy(true);
    setNotice("");
    try {
      await work();
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "Request failed.");
    } finally {
      setBusy(false);
    }
  }
  function signed(work: () => void) {
    if (user) work();
    else setAuth("Sign in");
  }
  function go(t: string) {
    setTab(t);
    setNotice("");
    setRefresh(false);
  }
  const includes = (d: Doc, t: string) =>
    [d.title, d.body, d.source, ...d.entities.map((x) => x.name)]
      .join(" ")
      .toLowerCase()
      .includes(t.toLowerCase());
  const scoped = docs.filter((d) =>
    domain === 0
      ? !watch.length || watch.some((w) => includes(d, w.term))
      : d.details.sectors?.includes(domains[domain][1]) || includes(d, domains[domain][1]),
  );
  const reading = () => {
    if (speaking) {
      window.speechSynthesis.cancel();
      speak(false);
      return;
    }
    const audio = new SpeechSynthesisUtterance(
      scoped
        .slice(0, 8)
        .map((d) => d.source + ". " + d.title)
        .join(". "),
    );
    audio.onend = audio.onerror = () => speak(false);
    speak(true);
    window.speechSynthesis.speak(audio);
  };
  const selectDomain = (idx: number) => {
    setDomain(idx);
    setAnswer(null);
    window.speechSynthesis?.cancel();
    speak(false);
  };
  async function download(days: number) {
    const r = await fetch("/api/report?days=" + days);
    if (!r.ok) throw Error("Report generation failed.");
    const link = document.createElement("a");
    link.href = URL.createObjectURL(await r.blob());
    link.download = "morning-pulse-" + days + "-day.pdf";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }
  const panel = (title: string, children: React.ReactNode) => (
    <section className="panel">
      <h2>{title}</h2>
      {children}
    </section>
  );
  return (
    <div className="shell">
      <aside>
        <div className="brand">
          <i>∿</i>
          <div>
            Morning Pulse<small>AI Intelligence</small>
          </div>
        </div>
        <label className="navLabel">WORKSPACE</label>
        <nav>
          {sections.map((t, i) => (
            <button
              key={t}
              aria-current={t === tab ? "page" : undefined}
              onClick={() => go(t)}
              className={t === tab ? "active" : ""}
            >
              <span>{marks[i]}</span>
              {t}
            </button>
          ))}
        </nav>
        <div className="account">
          <small>{user || "Personal workspace"}</small>
          <button
            onClick={() =>
              user
                ? act(async () => {
                    await api("logout", {});
                    setUser("");
                    setAnswer(null);
                  })
                : setAuth("Sign in")
            }
          >
            {user ? "Sign out" : "Sign in"}
          </button>
        </div>
      </aside>
      <main>
        <header>
          <div className="eyebrow">MARKET INTELLIGENCE</div>
          <div className="today">{date(new Date().toISOString())}</div>
        </header>
        {notice && (
          <div role="status" className="notice">
            {notice}
            <button aria-label="Dismiss" onClick={() => setNotice("")}>
              ×
            </button>
          </div>
        )}
        {tab === "Dashboard" ? (
          <>
            <div className="hero">
              <div>
                <h1>
                  Morning <em>Pulse</em> AI
                </h1>
                <p>
                  Multi-domain intelligence briefing grounded in source
                  evidence.
                </p>
                <div className="actions">
                  <button
                    className="primary"
                    disabled={busy}
                    onClick={() => signed(() => act(() => download(7)))}
                  >
                    ✧　Weekly Briefing
                  </button>
                  <button onClick={() => signed(() => setRefresh(!refresh))}>
                    ⟳　Refresh Intel
                  </button>
                </div>
              </div>
              <div className="pod">
                <span className="podIcon">♫</span>
                <div>
                  <b>Morning Pulse Podcast</b>
                  <small>Audio briefing · {domains[domain][0]}</small>
                </div>
                <button
                  aria-label={
                    speaking ? "Stop audio briefing" : "Play audio briefing"
                  }
                  disabled={!scoped.length || !window.speechSynthesis}
                  onClick={reading}
                >
                  {speaking ? "■" : "▶"}
                </button>
              </div>
            </div>
            {refresh && (
              <form
                className="toolbar"
                onSubmit={(e) => {
                  e.preventDefault();
                  act(async () => {
                    const result = await api("collect", { term: topic });
                    await load();
                    setNotice(
                      result
                        .map(
                          (r: {
                            source: string;
                            added: number;
                            error?: string;
                          }) =>
                            r.source + " — " + (r.error || r.added + " new"),
                        )
                        .join(" · "),
                    );
                    setRefresh(false);
                  });
                }}
              >
                <input
                  aria-label="Collection topic"
                  placeholder="Company or market topic"
                  value={topic}
                  onChange={(e) => setTopic(e.target.value)}
                  required
                />
                <button disabled={busy}>
                  {busy ? "Collecting…" : "Collect sources"}
                </button>
              </form>
            )}
            <h3>Select intelligence domain</h3>
            <div className="domains">
              {domains.map(([name, sub, icon], i) => (
                <button
                  className={domain === i ? "chosen" : ""}
                  key={name}
                  onClick={() => selectDomain(i)}
                >
                  <span>{icon}</span>
                  <div>
                    <b>{name}</b>
                    <small>{sub || "Your watchlist"}</small>
                  </div>
                </button>
              ))}
            </div>
            <div className="focus">
              <div className="focusIcon">{domains[domain][2]}</div>
              <div>
                <h2>
                  {domain === 0
                    ? "Your intelligence briefing"
                    : domains[domain][0]}
                </h2>
                <p>
                  {domain === 0
                    ? "Latest developments across your monitored sources."
                    : updates[domains[domain][1]]?.failed
                      ? "The latest feed check failed. A retry is scheduled."
                      : updates[domains[domain][1]]?.updated
                        ? "Daily feed checked " + new Date(updates[domains[domain][1]].updated!).toLocaleString() + "."
                        : "Waiting for the first daily feed update."}
                </p>
              </div>
              <button onClick={() => go("RAG Query")}>
                ✧　Ask Intelligence
              </button>
            </div>
            <div className="columns">
              {panel(
                "Latest Official Announcements",
                <Entries
                  docs={scoped.slice(0, 8)}
                  empty={
                    loaded
                      ? "No documents collected for this view."
                      : "Loading source records…"
                  }
                />,
              )}
              {panel(
                "Emerging Trends",
                <>
                  <small>Story clusters · past 7 days vs previous 7</small>
                  {trends.length ? (
                    trends.slice(0, 8).map((t) => (
                      <p key={t.topic}>
                        {t.topic}{" "}
                        <b>
                          {t.current} ({t.change > 0 ? "+" : ""}
                          {t.change})
                        </b>
                      </p>
                    ))
                  ) : (
                    <p>No event activity in this period.</p>
                  )}
                  <button onClick={() => signed(() => act(() => download(1)))}>
                    Download daily report
                  </button>
                </>,
              )}
            </div>
          </>
        ) : tab === "RAG Query" ? (
          <>
            <h1>
              Multi-Domain <em>RAG Intelligence</em>
            </h1>
            <p>
              Evidence-grounded synthesis with citation tracking and temporal
              reasoning.
            </p>
            <div className="chips">
              {domains.map(([d], i) => (
                <button
                  className={domain === i ? "chosen" : ""}
                  key={d}
                  onClick={() => selectDomain(i)}
                >
                  {d}
                </button>
              ))}
            </div>
            <form
              className="panel"
              onSubmit={(e) => {
                e.preventDefault();
                signed(() =>
                  act(async () =>
                    setAnswer(
                      await api("ask", {
                        question: query,
                        k,
                        alpha,
                        domain: domains[domain][1],
                        verify,
                        timeline,
                      }),
                    ),
                  ),
                );
              }}
            >
              <div className="toolbar">
                <input
                  required
                  minLength={2}
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Ask a market intelligence question…"
                  aria-label="Market intelligence question"
                />
                <button className="primary" disabled={busy}>
                  {busy ? "Analyzing…" : "Analyze"}
                </button>
              </div>
              <div className="options">
                <label>
                  Top-K docs{" "}
                  <select value={k} onChange={(e) => setK(+e.target.value)}>
                    {[3, 5, 10, 20].map((n) => (
                      <option key={n}>{n}</option>
                    ))}
                  </select>
                </label>
                <label>
                  Alpha (hybrid){" "}
                  <input
                    type="range"
                    min="0"
                    max="1"
                    step=".1"
                    value={alpha}
                    onChange={(e) => setAlpha(+e.target.value)}
                  />{" "}
                  {alpha}
                </label>
                <label>
                  <input
                    type="checkbox"
                    checked={verify}
                    onChange={(e) => setVerify(e.target.checked)}
                  />{" "}
                  Verify evidence
                </label>
                <label>
                  <input
                    type="checkbox"
                    checked={timeline}
                    onChange={(e) => setTimeline(e.target.checked)}
                  />{" "}
                  Build timeline
                </label>
              </div>
            </form>
            {answer &&
              panel(
                answer.status,
                <>
                  {answer.claims.map((c, i) => (
                    <p key={i}>
                      {c.text}{" "}
                      <a href={answer.evidence.find((d) => d.id === c.id)?.url}>
                        [{c.id}]
                      </a>
                    </p>
                  ))}
                  <Entries docs={answer.evidence} />
                  {answer.verification.length > 0 && (
                    <p>
                      {answer.evidence
                        .map((d) => "[" + d.id + "] " + d.verification.status)
                        .join(" · ")}
                    </p>
                  )}
                  {answer.timeline.length > 0 && (
                    <>
                      <h3>Evidence timeline</h3>
                      {answer.timeline.map((d) => (
                        <p key={d.id}>
                          {date(d.date)} · {d.title}
                        </p>
                      ))}
                    </>
                  )}
                </>,
              )}
          </>
        ) : tab === "Documents" ? (
          <>
            <h1>
              Document <em>Library</em>
            </h1>
            <p>Read original announcements and filings from official publishers.</p>
            <div className="toolbar">
              <input
                placeholder="Search by title, entity or source name…"
                aria-label="Search documents"
                value={filter}
                onChange={(e) => setFilter(e.target.value)}
              />
              <button onClick={() => act(load)}>⟳　Refresh</button>
            </div>
            <div className="chips">
              {kinds.map((v) => (
                <button
                  key={v}
                  className={v === kind ? "chosen" : ""}
                  onClick={() => setKind(v)}
                >
                  {v}
                </button>
              ))}
            </div>
            <Entries
              docs={docs.filter(
                (d) =>
                  includes(d, filter) &&
                  (kind === "All Sources" || kind === d.kind),
              )}
            />
          </>
        ) : tab === "Watchlist" ? (
          <>
            <h1>
              Your <em>Watchlist</em>
            </h1>
            <p>Monitor companies, competitors, industries and topics.</p>
            <form
              className="toolbar"
              onSubmit={(e) => {
                e.preventDefault();
                signed(() =>
                  act(async () => {
                    setWatch(await api("watchlist", { term }));
                    setTerm("");
                  }),
                );
              }}
            >
              <input
                required
                placeholder="Company, industry or topic"
                aria-label="Watchlist term"
                value={term}
                onChange={(e) => setTerm(e.target.value)}
              />
              <button className="primary">Add to watchlist</button>
            </form>
            {watch.map((w) => (
              <div className="item" key={w.id}>
                {w.term}
                <button
                  onClick={() =>
                    act(async () =>
                      setWatch(
                        await api("watchlist/" + w.id, undefined, "DELETE"),
                      ),
                    )
                  }
                >
                  Remove
                </button>
              </div>
            ))}
          </>
        ) : tab === "Competitors" ? (
          <>
            <h1>
              Competitor <em>Analysis</em>
            </h1>
            <p>
              Compare source coverage, events and sentiment across two
              companies.
            </p>
            <div className="columns equal">
              {[a, b].map((v, i) => (
                <section className="panel" key={i}>
                  <input
                    placeholder={"Company " + (i + 1)}
                    aria-label={"Company " + (i + 1)}
                    value={v}
                    onChange={(e) => (i ? setB : setA)(e.target.value)}
                  />
                  {v && (
                    <>
                      <p>
                        {docs.filter((d) => includes(d, v)).length} matching
                        documents
                      </p>
                      <Entries docs={docs.filter((d) => includes(d, v))} />
                    </>
                  )}
                </section>
              ))}
            </div>
          </>
        ) : tab === "Timeline" ? (
          <>
            <h1>
              Market <em>Timeline</em>
            </h1>
            <p>
              Business events grouped by story, ordered by latest source date.
            </p>
            {Array.from(
              new Set(
                docs.filter((d) => d.events.length).map((d) => d.cluster),
              ),
            ).map((id) => (
              <section className="panel" key={id}>
                <h2>{docs.find((d) => d.cluster === id)?.title}</h2>
                <Entries docs={docs.filter((d) => d.cluster === id)} />
              </section>
            ))}
            {!docs.some((d) => d.events.length) && (
              <p>No dated events collected.</p>
            )}
          </>
        ) : (
          <>
            <h1>
              Evidence <em>Verification</em>
            </h1>
            <p>
              Inspect source attribution, related coverage and potential
              conflicts.
            </p>
            {[
              "Potential conflict",
              "Corroborating coverage",
              "Primary source",
              "Unverified",
            ].map((s) => (
              <section className="panel" key={s}>
                <h2>{s}</h2>
                <Entries
                  docs={docs.filter((d) => d.verification.status === s)}
                />
              </section>
            ))}
          </>
        )}
      </main>
      {auth && (
        <dialog open aria-label={auth}>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const data = new FormData(e.currentTarget);
              act(async () => {
                const u = await api(
                  auth === "Sign in" ? "login" : "register",
                  Object.fromEntries(data),
                );
                setUser(u.email);
                setAuth("");
              });
            }}
          >
            <h2>{auth}</h2>
            <label>
              Email
              <input name="email" type="email" required />
            </label>
            <label>
              Password
              <input name="password" type="password" minLength={8} required />
            </label>
            {notice && <p role="alert">{notice}</p>}
            <button className="primary" disabled={busy}>
              {auth}
            </button>
            <button
              type="button"
              onClick={() => {
                setNotice("");
                setAuth(auth === "Sign in" ? "Create account" : "Sign in");
              }}
            >
              {auth === "Sign in" ? "Create account" : "Sign in"}
            </button>
            <button type="button" onClick={() => setAuth("")}>
              Close
            </button>
          </form>
        </dialog>
      )}
    </div>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
