"use client";
import { useEffect, useState, useRef } from "react";
import {
  AudioLines,
  LayoutGrid,
  Package,
  ClipboardList,
  ListChecks,
  Mic,
  Square,
  ArrowRight,
  ArrowUpRight,
  Upload,
  FileText,
  Type,
  Globe2,
  Volume2,
  X,
  Plus,
  Trash2,
  Search,
  Check,
  ChevronRight,
  Printer,
  Headphones,
} from "lucide-react";
const api = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";
async function call(
  path: string,
  body?: any,
  method = body ? "POST" : "GET",
  key = "",
  useCloud = false,
  retry = true,
): Promise<any> {
  const form = body instanceof FormData;
  const res = await fetch(api + path, {
    method,
    headers: {
      ...(api === "/api" ? await sessionHeaders(!retry) : {}),
      "X-VoiceLedger": "1",
      ...(useCloud ? { "X-Cloud": "1" } : {}),
      ...(key ? { "X-Groq-Key": key } : {}),
      ...(form || !body ? {} : { "Content-Type": "application/json" }),
    },
    body: form ? body : JSON.stringify(body),
  });
  if (res.status === 401 && retry && api === "/api")
    return call(path, body, method, key, useCloud, false) as Promise<any>;
  const data = await res.json().catch(() => null);
  if (!res.ok)
    throw Error(
      data?.detail?.message ||
        data?.detail?.[0]?.msg ||
        data?.detail ||
        "Request failed",
    );
  return data;
}
const money = (v: number) =>
  (v / 100).toLocaleString("en-IN", { style: "currency", currency: "INR" });
const pages = ["Overview", "Orders", "Catalogue", "Tasks"];
const icons = [LayoutGrid, ClipboardList, Package, ListChecks];
import { Pulse } from "./Motion";
import Access from "./Access";
import { sessionHeaders } from "./auth";
import Sound from "./Sound";
export default function Home() {
  return (
    <Access>
      {(business, controls) => (
        <Studio business={business} controls={controls} />
      )}
    </Access>
  );
}
function Studio({
  business,
  controls,
}: {
  business: string;
  controls: React.ReactNode;
}) {
  const [page, P] = useState(0),
    [orders, O] = useState<any[]>([]),
    [products, B] = useState<any[]>([]),
    [tasks, T] = useState<any[]>([]),
    [customers, C] = useState<any[]>([]);
  const [busy, W] = useState(""),
    [error, E] = useState(""),
    [text, S] = useState(""),
    [doc, D] = useState(""),
    [lang, L] = useState("auto"),
    [key, setKey] = useState(""),
    [cloud, A] = useState(false),
    [recording, R] = useState(false),
    [writing, H] = useState(false);
  const [job, J] = useState<number>(),
    [order, U] = useState<any>(),
    [answer, V] = useState<any>(),
    [query, Q] = useState(""),
    [ack, K] = useState(false),
    [filter, F] = useState(""),
    [time, Y] = useState(0);
  const audio = useRef<HTMLInputElement>(null),
    file = useRef<HTMLInputElement>(null),
    rec = useRef<MediaRecorder | null>(null);
  async function refresh() {
    const [a, b, c, d] = await Promise.all(
      ["/orders?limit=200", "/products", "/customers", "/tasks"].map((p) =>
        call(p),
      ),
    );
    O(a);
    B(b);
    C(c);
    T(d);
  }
  async function run(label: string, fn: () => Promise<void>) {
    E("");
    W(label);
    try {
      await fn();
    } catch (e: any) {
      E(
        e.message === "Failed to fetch"
          ? "Cannot reach the API. Start the backend and reload."
          : e.message,
      );
    } finally {
      W("");
    }
  }
  useEffect(() => {
    run("Connecting", refresh);
    return () => {
      rec.current?.stream.getTracks().forEach((t) => t.stop());
    };
  }, []);
  useEffect(() => {
    if (recording) {
      let timer = setInterval(() => Y((n) => n + 1), 1000);
      return () => clearInterval(timer);
    }
  }, [recording]);
  const [direction, slide] = useState(1);
  function nav(i: number) {
    slide(i < page ? -1 : 1);
    P(i);
    U(null);
    Q("");
    F("");
    E("");
    window.scrollTo(0, 0);
  }
  function show(o: any) {
    setEdited({});
    U(o);
    K(false);
    window.scrollTo(0, 0);
  }
  function upload(f: File, isDoc = false) {
    run(isDoc ? "Reading document" : "Transcribing audio", async () => {
      const data = new FormData();
      data.append("file", f);
      data.append("language", lang);
      const r = await call(
        isDoc ? "/documents" : "/transcribe",
        data,
        "POST",
        !isDoc && cloud ? key.trim() : "",
        !isDoc && cloud,
      );
      H(true);
      V(null);
      if (isDoc) D(r.text);
      else {
        if (!r.transcript)
          throw Error("No speech detected. Try recording again.");
        S(r.transcript);
        J(r.job_id);
      }
    });
  }
  function mic() {
    if (recording) {
      rec.current?.stop();
      R(false);
      return;
    }
    run("Opening microphone", async () => {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      try {
        const recorder = new MediaRecorder(stream);
        rec.current = recorder;
        const chunks: Blob[] = [];
        recorder.ondataavailable = (e) => chunks.push(e.data);
        recorder.onstop = () => {
          stream.getTracks().forEach((t) => t.stop());
          R(false);
          upload(
            new File(
              chunks,
              recorder.mimeType.includes("mp4") ? "voice.mp4" : "voice.webm",
              { type: recorder.mimeType },
            ),
          );
        };
        recorder.start();
        Y(0);
        R(true);
      } catch (e) {
        stream.getTracks().forEach((t) => t.stop());
        throw e;
      }
    });
  }
  function submit() {
    run("Checking request", async () => {
      const r = await call(
        "/assistant",
        {
          transcript: text.trim() || doc,
          document: doc,
          cloud,
          job_id: job,
        },
        "POST",
        cloud ? key.trim() : "",
      );
      if (r.order_id) {
        show(r);
        S("");
        D("");
        J(undefined);
        H(false);
        V(null);
        await refresh();
      } else V(r);
    });
  }
  function mutate(body: any, action = "") {
    run("Saving", async () => {
      show(
        await call(
          "/orders/" + order.order_id + action,
          body,
          action ? "POST" : "PATCH",
        ),
      );
      await refresh();
    });
  }
  const [edited, setEdited] = useState<Record<number, string>>({});
  const dirty = order?.items.some(
    (item: any) =>
      edited[item.item_id] !== undefined &&
      Number(edited[item.item_id]) !== item.quantity,
  );
  const draft = order?.status === "draft",
    pending = orders.filter((o) => o.status === "draft").length;
  const matching = orders.filter(
    (o) =>
      (!filter || o.status === filter) &&
      ((o.customer?.name || "") + " " + o.order_id)
        .toLowerCase()
        .includes(query.toLowerCase()),
  );
  return (
    <>
      <aside>
        <strong>
          <AudioLines />
          VoiceLedger
        </strong>
        <small>WORKSPACE</small>
        <nav style={{ "--position": page } as React.CSSProperties}>
          {pages.map((p, i) => {
            const Icon = icons[i];
            return (
              <button
                disabled={recording || !!busy}
                className={i === page ? "active" : ""}
                key={p}
                onClick={() => nav(i)}
              >
                <Icon />
                {p}
                {i === 1 && pending > 0 && <b>{pending}</b>}
              </button>
            );
          })}
        </nav>
        {controls}
        <footer>
          <b>VL</b>
          <div>
            {business}
            <span>Owner workspace</span>
          </div>
        </footer>
      </aside>
      <main className="studio-enter">
        <header>
          <div>
            <small>WORKSPACE &nbsp; / &nbsp; {pages[page].toUpperCase()}</small>
            <h1>
              {order
                ? "Order #" + order.order_id
                : page
                  ? pages[page]
                  : "Order studio"}
            </h1>
          </div>
          {page || order ? (
            <button className="dark" onClick={() => nav(0)}>
              <Plus />
              New request
            </button>
          ) : (
            <label className="language">
              <Globe2 />
              <select
                aria-label="Speech language"
                value={lang}
                onChange={(e) => L(e.target.value)}
              >
                <option value="auto">Auto detect</option>
                <option value="en">English</option>
                <option value="hi">Hindi / Hinglish</option>
              </select>
            </label>
          )}
        </header>
        {error && (
          <div role="alert">
            {error}
            <button onClick={() => E("")}>
              <X />
            </button>
          </div>
        )}
        {busy && <div role="status">{busy}…</div>}
        <fieldset
          key={page}
          className={direction === 1 ? "slide-next" : "slide-back"}
          disabled={!!busy}
        >
          {order ? (
            <section className="panel">
              <div className="row">
                <button onClick={() => nav(1)}>← Orders</button>
                <em className={order.status}>{order.status}</em>
                {order.invoice && (
                  <button onClick={() => window.print()}>
                    <Printer />
                    Print
                  </button>
                )}
              </div>
              {order.invoice && <h2>Draft invoice · {order.invoice.number}</h2>}
              {order.source && <p>{order.source}</p>}
              {order.document && (
                <details>
                  <summary>Attached document</summary>
                  <pre>{order.document}</pre>
                </details>
              )}
              <div className="row">
                {draft ? (
                  <>
                    <select
                      aria-label="Customer"
                      value={order.customer?.id || ""}
                      onChange={(e) => mutate({ customer_id: +e.target.value })}
                    >
                      <option value="" disabled>
                        Choose customer
                      </option>
                      {customers.map((c) => (
                        <option value={c.id} key={c.id}>
                          {c.name}
                        </option>
                      ))}
                    </select>
                    <input
                      aria-label="Delivery date"
                      type="date"
                      value={order.deadline || ""}
                      onChange={(e) =>
                        mutate({ deadline: e.target.value || null })
                      }
                    />
                  </>
                ) : (
                  <h3>
                    {order.customer?.name} · Delivery{" "}
                    {order.delivery?.date || order.deadline || "unscheduled"}{" "}
                    {order.delivery?.status}
                  </h3>
                )}
              </div>
              {order.items.map((i: any) => (
                <div className="line" key={i.item_id}>
                  <div>
                    {i.name}
                    <span>
                      {money(i.unit_price_paise)} / {i.unit}
                    </span>
                  </div>
                  {draft ? (
                    <form
                      key={i.quantity}
                      onSubmit={(e) => {
                        e.preventDefault();
                        mutate({
                          set_quantity: [
                            {
                              item_id: i.item_id,
                              quantity: Number(
                                new FormData(e.currentTarget).get("qty"),
                              ),
                            },
                          ],
                        });
                      }}
                    >
                      <input
                        aria-label={"Quantity of " + i.name}
                        onChange={(e) =>
                          setEdited({ ...edited, [i.item_id]: e.target.value })
                        }
                        value={edited[i.item_id] ?? i.quantity}
                        name="qty"
                        type="number"
                        min="1"
                        required
                      />
                      <button title="Save quantity">
                        <Check />
                      </button>
                      <button
                        title="Remove"
                        type="button"
                        onClick={() => mutate({ remove_item_ids: [i.item_id] })}
                      >
                        <Trash2 />
                      </button>
                    </form>
                  ) : (
                    <b>× {i.quantity}</b>
                  )}
                  <b>{money(i.line_total_paise)}</b>
                </div>
              ))}
              {draft && (
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    const data = new FormData(e.currentTarget);
                    mutate({
                      add_items: [
                        {
                          sku: data.get("sku"),
                          quantity: Number(data.get("qty")),
                        },
                      ],
                    });
                  }}
                >
                  <select
                    name="sku"
                    aria-label="Product"
                    required
                    defaultValue=""
                  >
                    <option value="" disabled>
                      Select product
                    </option>
                    {products.map((p) => (
                      <option value={p.sku} key={p.sku}>
                        {p.name} ({p.stock})
                      </option>
                    ))}
                  </select>
                  <input
                    aria-label="New quantity"
                    type="number"
                    min="1"
                    name="qty"
                    required
                    defaultValue={1}
                  />
                  <button>
                    <Plus />
                    Add
                  </button>
                </form>
              )}
              <p>
                Subtotal {money(order.totals.subtotal_paise)} · GST{" "}
                {money(order.totals.gst_paise)}
              </p>
              <h2>Total {money(order.totals.total_paise)}</h2>
              {order.flags.map((f: any, i: number) => (
                <p className={f.level} key={i}>
                  {f.message}{" "}
                  {f.item_index != null && f.code !== "OUT_OF_STOCK" && (
                    <button
                      onClick={() =>
                        confirm(
                          "Dismiss warnings for this line? Add any missing replacement item separately.",
                        ) && mutate({ dismiss_item_indexes: [f.item_index] })
                      }
                    >
                      Dismiss line warning
                    </button>
                  )}
                </p>
              ))}
              {draft && (
                <>
                  {!!order.flags.length && (
                    <label>
                      <input
                        type="checkbox"
                        checked={ack}
                        onChange={(e) => K(e.target.checked)}
                      />{" "}
                      I checked all quantities, products and warnings.
                    </label>
                  )}
                  <div className="row">
                    <button
                      onClick={() => {
                        if (confirm("Reject this draft?"))
                          mutate({}, "/reject");
                      }}
                    >
                      Reject draft
                    </button>
                    <button
                      className="dark"
                      disabled={
                        dirty || order.blocked || (!!order.flags.length && !ack)
                      }
                      onClick={() => {
                        if (
                          confirm(
                            "Confirm " +
                              money(order.totals.total_paise) +
                              " and deduct stock for " +
                              order.items
                                .map((i: any) => i.quantity + " × " + i.name)
                                .join(", ") +
                              "?",
                          )
                        )
                          mutate({ acknowledge_yellow: ack }, "/confirm");
                      }}
                    >
                      {dirty ? "Save quantity first" : "Confirm order"}{" "}
                      <ArrowRight />
                    </button>
                  </div>
                </>
              )}
            </section>
          ) : (
            <>
              {page === 0 && (
                <>
                  <section className={"hero " + (recording ? "live" : "")}>
                    <Sound active={recording} />
                    <div>
                      <small>
                        <i />
                        {recording ? "LISTENING" : "VOICE CAPTURE"}
                      </small>
                      <h2>
                        {recording ? (
                          "Listening…"
                        ) : (
                          <>
                            Speak your <strong>order.</strong>
                          </>
                        )}
                      </h2>
                      <p>
                        {recording
                          ? "Recording · " + time + "s"
                          : "Record in English, Hindi or Hinglish."}
                      </p>
                    </div>
                    <button
                      className="mic"
                      aria-label={recording ? "Stop recording" : "Record"}
                      onClick={mic}
                    >
                      {recording ? <Square /> : <Mic />}
                    </button>
                  </section>
                  <div className="actions">
                    {[Upload, FileText, Type].map((Icon, i) => (
                      <button
                        disabled={recording}
                        key={i}
                        onClick={() =>
                          i === 0
                            ? audio.current?.click()
                            : i === 1
                              ? file.current?.click()
                              : H(true)
                        }
                      >
                        <Icon />
                        {["Upload audio", "Attach document", "Type request"][i]}
                        <ArrowUpRight />
                      </button>
                    ))}
                  </div>
                  {!recording && (
                    <Pulse
                      values={[
                        pending,
                        products.length,
                        tasks.filter((t) => t.status === "open").length,
                      ]}
                      onOpen={(i) => {
                        nav(i);
                        if (i === 1) F("draft");
                      }}
                    />
                  )}
                  <details className="cloud">
                    <summary>
                      {cloud
                        ? key
                          ? "Groq cloud enabled"
                          : "Server AI enabled"
                        : "Catalogue matching"}{" "}
                      · Speech &amp; AI settings
                    </summary>
                    <label>
                      <input
                        type="checkbox"
                        checked={cloud}
                        onChange={(e) => A(e.target.checked)}
                      />
                      Use cloud AI for this session
                    </label>
                    {cloud && (
                      <>
                        <input
                          type="password"
                          aria-label="Groq API key"
                          placeholder="Groq API key (session only)"
                          autoComplete="off"
                          value={key}
                          onChange={(e) => setKey(e.target.value)}
                        />
                        <p>
                          With a Groq key, audio and requests go to Groq for
                          Whisper Large and GPT-OSS extraction. Leave the field
                          empty to use a configured server key. Clear the key by
                          reloading.
                        </p>
                      </>
                    )}
                  </details>
                  <input
                    hidden
                    type="file"
                    accept="audio/*,.m4a,.ogg"
                    ref={audio}
                    onChange={(e) => {
                      if (e.target.files?.[0]) upload(e.target.files[0]);
                      e.target.value = "";
                    }}
                  />
                  <input
                    hidden
                    type="file"
                    accept=".txt,.csv,.pdf,.jpg,.jpeg,.png"
                    ref={file}
                    onChange={(e) => {
                      if (e.target.files?.[0]) upload(e.target.files[0], true);
                      e.target.value = "";
                    }}
                  />
                  {writing && (
                    <section className="panel">
                      <div className="row">
                        <h2>Review request</h2>
                        <button
                          onClick={() => {
                            S("");
                            D("");
                            J(undefined);
                            H(false);
                            V(null);
                          }}
                        >
                          <X />
                          Clear
                        </button>
                      </div>
                      <textarea
                        aria-label="Request"
                        placeholder="ABC Traders needs 20 bags of basmati rice and 10 packets of sugar by Friday"
                        value={text}
                        onChange={(e) => S(e.target.value)}
                      />
                      {doc && (
                        <>
                          <h3>Document text</h3>
                          <textarea
                            aria-label="Document"
                            value={doc}
                            onChange={(e) => D(e.target.value)}
                          />
                        </>
                      )}
                      <div className="row">
                        <button
                          onClick={() =>
                            speechSynthesis.speak(
                              new SpeechSynthesisUtterance(text || doc),
                            )
                          }
                        >
                          <Volume2 />
                          Read back
                        </button>
                        <button
                          className="dark"
                          disabled={recording || !(text.trim() || doc)}
                          onClick={submit}
                        >
                          Analyse request <ArrowRight />
                        </button>
                      </div>
                      {answer && (
                        <>
                          <h3>{answer.intent.replace("_", " ")}</h3>
                          {answer.products.map((p: any, i: number) => (
                            <p key={i}>
                              {p.name} · {p.stock} in stock · {money(p.price)} /{" "}
                              {p.unit} before GST
                            </p>
                          ))}
                          {answer.totals.total_paise > 0 &&
                            money(answer.totals.total_paise)}
                          {answer.flags.map((f: any, i: number) => (
                            <p key={i}>{f.message}</p>
                          ))}
                        </>
                      )}
                    </section>
                  )}
                  <div className="row">
                    <h2>Recent orders</h2>
                    <button disabled={recording} onClick={() => nav(1)}>
                      View all <ArrowRight />
                    </button>
                  </div>
                </>
              )}
              {page === 1 && (
                <select
                  aria-label="Status"
                  value={filter}
                  onChange={(e) => F(e.target.value)}
                >
                  <option value="">All statuses</option>
                  {["draft", "confirmed", "rejected"].map((s) => (
                    <option key={s}>{s}</option>
                  ))}
                </select>
              )}
              {(page === 1 || page === 2) && (
                <input
                  type="search"
                  placeholder={
                    page === 1
                      ? "Find customer or order number"
                      : "Search product, SKU or alias"
                  }
                  value={query}
                  onChange={(e) => Q(e.target.value)}
                />
              )}
              <section className="list">
                {page < 2 ? (
                  <>
                    {matching.slice(0, page ? 200 : 5).map((o) => (
                      <button
                        disabled={recording}
                        className="line"
                        key={o.order_id}
                        onClick={() =>
                          run("Opening", async () =>
                            show(await call("/orders/" + o.order_id)),
                          )
                        }
                      >
                        <div>
                          {o.customer?.name || "Choose customer"}
                          <span>
                            #{o.order_id} · {o.deadline || "No date"}
                          </span>
                        </div>
                        <em className={o.status}>{o.status}</em>
                        <b>{money(o.total_paise)}</b>
                        <ChevronRight />
                      </button>
                    ))}
                    {!matching.length && (
                      <article>
                        <ClipboardList />
                        <h3>{page ? "No matching orders" : "No orders yet"}</h3>
                        Record or type a request to create a draft.
                      </article>
                    )}
                  </>
                ) : page === 2 ? (
                  products
                    .filter((p) =>
                      [p.name, p.sku, ...p.aliases]
                        .join(" ")
                        .toLowerCase()
                        .includes(query.toLowerCase()),
                    )
                    .map((p) => (
                      <div className="line" key={p.sku}>
                        <div>
                          {p.name}
                          <span>
                            {p.sku} · GST {p.gst_percent}%
                          </span>
                        </div>
                        {p.stock} in stock
                        <b>
                          {money(p.price_paise)} / {p.unit}
                        </b>
                      </div>
                    ))
                ) : tasks.length ? (
                  tasks.map((t) => (
                    <div className="line" key={t.id}>
                      <div>
                        {t.note}
                        <span>
                          Order #{t.order_id} · {t.due_date}
                        </span>
                      </div>
                      {t.status === "open" ? (
                        <button
                          onClick={() =>
                            run("Completing", async () => {
                              await call("/tasks/" + t.id + "/complete", {});
                              await refresh();
                            })
                          }
                        >
                          Complete <Check />
                        </button>
                      ) : (
                        "Done"
                      )}
                    </div>
                  ))
                ) : (
                  <article>No follow-ups yet</article>
                )}
              </section>
            </>
          )}
        </fieldset>
      </main>
    </>
  );
}
