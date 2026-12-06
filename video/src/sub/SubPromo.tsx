// საბმიშენის 2-წუთიანი პრომო-დემო, README-ის (origin/main) მიხედვით. ხმის გარეშე, მშვიდი სტილი (ChillPromo-ს კომპონენტები).
import React from "react";
import { AbsoluteFill, Img, interpolate, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { TransitionSeries, springTiming } from "@remotion/transitions";
import { fade } from "@remotion/transitions/fade";
import { slide } from "@remotion/transitions/slide";
import { C, s } from "../theme";
import {
  useP, Blur, Scene, Strike, Chapter, H, Sub, BrowserClip, Card, CardHead, Row, Btn, Wordmark, Digit, GOLD, ease, clamp,
} from "../promo3/Promo3";

const SCENES = {
  hook: 7, single: 4.6, brand: 5, find: 10, stop: 9.5, confirm: 7, pay: 10, proof: 7.5, refund: 10, failures: 12.5,
  arch: 13, tests: 8.8, everyday: 10, stack: 7, end: 8,
};
const T = 20;

// ---------- დამხმარე ----------

/** ნამდვილი სქრინშოტი ბრაუზერის ჩარჩოში */
const Shot: React.FC<{ src: string; at?: number; width: number; url: string; tiltFrom?: number; tiltTo?: number; zoomTo?: number }> = (
  { src, at = 0, width, url, tiltFrom = -14, tiltTo = -5, zoomTo = 1.06 },
) => {
  const frame = useCurrentFrame();
  const { durationInFrames: d } = useVideoConfig();
  const p = useP(at, 30);
  const rot = interpolate(frame, [at, d], [tiltFrom, tiltTo], clamp);
  const z = interpolate(frame, [at, d], [1, zoomTo], clamp);
  return (
    <div style={{ perspective: 2400 }}>
      <div style={{ width, borderRadius: 22, overflow: "hidden", background: "#fff", opacity: p,
        transform: `translateY(${(1 - p) * 80}px) rotateY(${rot}deg) rotateX(4deg)`,
        boxShadow: "0 60px 120px rgba(0,0,0,.35), 0 0 0 1px rgba(0,0,0,.06)" }}>
        <div style={{ height: 44, background: "#F1F2F4", display: "flex", alignItems: "center", gap: 9, padding: "0 18px",
          borderBottom: "1px solid #E4E6EA" }}>
          {["#FF5F57", "#FEBC2E", "#28C840"].map((c) => <span key={c} style={{ width: 13, height: 13, borderRadius: 7, background: c }} />)}
          <span style={{ marginLeft: 20, flex: 1, maxWidth: 380, height: 26, borderRadius: 8, background: "#fff", fontSize: 15,
            color: C.mute, display: "flex", alignItems: "center", paddingLeft: 14 }}>{url}</span>
        </div>
        <div style={{ aspectRatio: "1280 / 576", overflow: "hidden" }}>
          <Img src={staticFile(src)} style={{ width: "100%", height: "100%", objectFit: "cover", transform: `scale(${z})`, transformOrigin: "50% 40%" }} />
        </div>
      </div>
    </div>
  );
};

const Pill: React.FC<{ at: number; children: React.ReactNode; dark?: boolean; tone?: string }> = ({ at, children, dark, tone }) => (
  <Blur at={at} style={{ display: "inline-flex", alignItems: "center", gap: 12, fontSize: 26, fontWeight: 600, padding: "10px 20px",
    borderRadius: 999, background: dark ? "rgba(255,255,255,.07)" : "#fff", color: tone ?? (dark ? "#E5E7EB" : C.ink),
    border: dark ? "1px solid rgba(255,255,255,.14)" : `1px solid ${C.line}` }}>{children}</Blur>
);

const Mono: React.FC<{ children: React.ReactNode; style?: React.CSSProperties }> = ({ children, style }) => (
  <span style={{ fontFamily: "'JetBrains Mono', ui-monospace, monospace", ...style }}>{children}</span>
);

// ---------- სცენები ----------

const Hook: React.FC = () => {
  const frame = useCurrentFrame();
  const second = frame >= s(2.4);
  const H1 = 300;
  const over = useP(s(4.4), 18);
  return (
    <Scene dark>
      <AbsoluteFill style={{ alignItems: "center", justifyContent: "center" }}>
        <div style={{ position: "relative" }}>
          <div style={{ height: 60, fontSize: 46, fontWeight: 500, color: "#D5D8DD" }}>
            {!second ? <Blur at={6}>დამტკიცებული ლიმიტი</Blur> : <Blur at={s(2.4)}>კალამი 3₾ + მიტანა 5₾</Blur>}
          </div>
          <Blur at={12} style={{ fontSize: H1, fontWeight: 800, letterSpacing: "-0.05em", height: H1, lineHeight: `${H1}px`,
            display: "flex", fontVariantNumeric: "tabular-nums" }}>
            <Digit from={3} to={8} at={s(2.6)} dur={34} h={H1} spins={2} /><span>₾</span>
          </Blur>
          <div style={{ position: "absolute", left: 0, top: 60 + H1 + 20, opacity: over, filter: `blur(${(1 - over) * 10}px)`,
            display: "flex", alignItems: "center", gap: 16, fontSize: 40, fontWeight: 700, color: "#FCD34D", whiteSpace: "nowrap" }}>
            <span style={{ background: "#F59E0B", color: "#111", borderRadius: 12, padding: "4px 16px" }}>⏸</span>
            გადახდამდე შეჩერდა
          </div>
        </div>
      </AbsoluteFill>
    </Scene>
  );
};

const Single: React.FC = () => (
  <Scene dark>
    <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", textAlign: "center" }}>
      <Blur at={4} dur={28} style={{ fontSize: 96, fontWeight: 800, letterSpacing: "-0.04em" }}>მოდელი ლიმიტს ვერ ცვლის.</Blur>
      <Blur at={s(1.5)} style={{ fontSize: 40, color: "#9AA0A8", marginTop: 26 }}>
        და შეკვეთას „გადახდილად“ ვერ მონიშნავს მხოლოდ იმით, რომ ასე თქვა.
      </Blur>
    </AbsoluteFill>
  </Scene>
);

const Brand: React.FC = () => (
  <Scene>
    <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", textAlign: "center" }}>
      <Wordmark at={4} size={270} />
      <Blur at={s(1.6)} style={{ fontSize: 46, color: C.ink2, marginTop: 40 }}>
        ყიდვა აგენტს მიანდე. <b style={{ color: C.ink }}>ხარჯვას შენ აკონტროლებ.</b>
      </Blur>
      <Blur at={s(2.6)} style={{ fontSize: 26, color: C.mute, marginTop: 24 }}>
        ქართულენოვანი სავაჭრო აგენტი · Claude + დამოუკიდებელი Agent Firewall
      </Blur>
    </AbsoluteFill>
  </Scene>
);

const Find: React.FC = () => (
  <Scene>
    <AbsoluteFill style={{ flexDirection: "row", alignItems: "center", padding: "0 0 0 130px" }}>
      <div style={{ width: 700, flex: "none" }}>
        <Chapter n="01" label="ძებნა" />
        <H at={10} lines={["„კალამი მინდა“"]} size={92} />
        <Sub at={24}>
          Claude ქართულ მოთხოვნას იგებს და ინსტრუმენტებით ეძებს მაღაზიის კატალოგში (MCP). ფასი, ფოტო და მარაგი მაღაზიიდან მოდის, არა მოდელის ფანტაზიიდან.
        </Sub>
      </div>
      <div style={{ position: "relative", flex: 1, height: 1000 }}>
        <div style={{ position: "absolute", left: 30, top: 110 }}>
          <Shot src="shots/agent-home.jpg" at={6} width={1000} url="127.0.0.1:8501 · Agent Guard" />
        </div>
        <div style={{ position: "absolute", left: 120, top: 560 }}>
          <Shot src="shots/pen-card.jpg" at={s(2.4)} width={940} url="აგენტი · კალამი · 3 ₾" tiltFrom={-10} tiltTo={-3} />
        </div>
      </div>
    </AbsoluteFill>
  </Scene>
);

const Stop: React.FC = () => (
  <Scene dark>
    <AbsoluteFill style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", padding: "0 110px" }}>
      <Blur at={6} style={{ width: 520, fontSize: 58, fontWeight: 800, letterSpacing: "-0.03em", color: "#80868F", lineHeight: 1.12 }}>
        ჯამი ლიმიტს<br />აჭარბებს?<br /><Strike at={s(1.8)} color="#C9CDD3">აგენტი იხდის.</Strike>
      </Blur>
      <div style={{ position: "relative", width: 600, height: 760 }}>
        <Card at={10} width={600} style={{ left: 0, top: 110 }}>
          <CardHead icon="⏸" title="გადახდა შეჩერდა" tone={GOLD} />
          <div style={{ marginTop: 18 }}>
            <Row k="კალამი" v="3.00₾" />
            <Row k="მიტანა" v="5.00₾" />
            <Row k="შეკვეთის ჯამი" v="8.00₾" bold />
            <Row k="დამტკიცებული ლიმიტი" v="3.00₾" tone={GOLD} bold />
          </div>
          <div style={{ fontSize: 24, color: C.ink2, marginTop: 14 }}>ჯამი checkout-ში ჩანს — ცალკე „ჯამის ჩვენება“ არ სჭირდება.</div>
        </Card>
      </div>
      <div style={{ width: 540 }}>
        <Blur at={s(2.4)} style={{ fontSize: 80, fontWeight: 800, letterSpacing: "-0.035em" }}>Firewall აჩერებს.</Blur>
        <Sub at={s(2.8)} dark>ცალკე სერვისი ამოწმებს, ეტევა თუ არა ნამდვილი კალათა ხელმოწერილ მანდატში: allow / deny / ადამიანის გადაწყვეტილება.</Sub>
      </div>
    </AbsoluteFill>
  </Scene>
);

const Confirm: React.FC = () => {
  const frame = useCurrentFrame();
  const limit = Math.round(interpolate(frame, [s(2.2), s(3.2)], [3, 8], { ...clamp, easing: ease }));
  return (
    <Scene>
      <AbsoluteFill style={{ flexDirection: "row", alignItems: "center", padding: "0 130px" }}>
        <div style={{ position: "relative", width: 860, height: 900, flex: "none" }}>
          <Card at={10} width={620} style={{ left: 100, top: 230 }}>
            <CardHead icon="✍️" title="დაადასტურე ახალი თანხა" />
            <div style={{ marginTop: 18 }}>
              <Row k="ლიმიტი" v={<span style={{ fontVariantNumeric: "tabular-nums" }}>{limit}.00₾</span>} bold />
              <Row k="შეკვეთის ჯამი" v="8.00₾" />
            </div>
            <div style={{ display: "flex", gap: 14, marginTop: 20 }}><Btn>8₾-ს ვადასტურებ</Btn><Btn ghost>არა</Btn></div>
          </Card>
        </div>
        <div style={{ paddingLeft: 30 }}>
          <Chapter n="02" label="ადამიანის დასტური" />
          <H at={10} lines={["ლიმიტს შენ ცვლი.", "აგენტი — არა."]} size={82} />
          <Sub at={26}>დასტური ეხება კონკრეტულ, ნაჩვენებ შეკვეთას. ფასი შეიცვალა? ძველი დასტური ჩუმად აღარ გამოიყენება.</Sub>
        </div>
      </AbsoluteFill>
    </Scene>
  );
};

const Pay: React.FC = () => (
  <Scene dark>
    <AbsoluteFill style={{ padding: "110px 130px 0" }}>
      <Chapter n="03" label="გადახდა · მხოლოდ სატესტო" dark />
      <H at={10} lines={["ორი სატესტო გზა, ერთი checkout."]} size={76} />
      <div style={{ position: "relative", height: 640 }}>
        <Card at={s(1.4)} width={760} style={{ left: 0, top: 70 }}>
          <CardHead icon="💳" title="დემო ბარათი · Flitt sandbox" />
          <div style={{ marginTop: 16 }}>
            <Row k="კარიბჭე" v="Flitt — TBC-ის რეკომენდებული" />
            <Row k="სცენარები" v="დადასტურება · უარი · რეფანდი" />
            <Row k="ინტერნეტის გარეშე" v="mock ბანკი, იგივე ბარათები" />
          </div>
        </Card>
        <Card at={s(2.6)} width={760} style={{ left: 900, top: 70 }}>
          <CardHead icon="◎" title="Solana Devnet" tone={C.green} />
          <div style={{ marginTop: 16 }}>
            <Row k="მაღაზია ამოწმებს" v="მიმღებს · თანხას" />
            <Row k="" v="memo-ს · ხელმოწერას" />
            <Row k="მხოლოდ ამის შემდეგ" v={<span style={{ color: C.green }}>✓ გადახდილია</span>} bold />
          </div>
        </Card>
        <Blur at={s(4.4)} style={{ position: "absolute", left: 0, top: 520, fontSize: 30, color: "#A3A9B1" }}>
          RPC შეცდომა ან pending ხელმოწერა ≠ გადახდილი. იგივე ტრანზაქცია მოწმდება ხელახლა — მეორე გადარიცხვა ავტომატურად არ იგზავნება.
        </Blur>
      </div>
    </AbsoluteFill>
  </Scene>
);

const Proof: React.FC = () => (
  <Scene>
    <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", textAlign: "center" }}>
      <Chapter n="✓" label="მტკიცებულება" at={4} />
      <Blur at={12} style={{ fontSize: 88, fontWeight: 800, letterSpacing: "-0.04em", marginTop: 34 }}>
        დადასტურებული Devnet ტრანზაქცია.
      </Blur>
      <div style={{ display: "flex", gap: 28, marginTop: 56 }}>
        {[["შეკვეთა", "8₾"], ["Devnet-ზე", "800,000 lamports"], ["ტოლია", "0.0008 test SOL"]].map(([k, v], i) => (
          <Blur key={k} at={30 + i * 10} style={{ background: "#fff", border: `1px solid ${C.line}`, borderRadius: 18, padding: "18px 28px",
            boxShadow: "0 10px 30px rgba(0,0,0,.08)", textAlign: "left" }}>
            <div style={{ fontSize: 16, letterSpacing: "0.18em", textTransform: "uppercase", color: C.mute, fontWeight: 600 }}>{k}</div>
            <div style={{ fontSize: 36, fontWeight: 700, marginTop: 4 }}>{v}</div>
          </Blur>
        ))}
      </div>
      <Blur at={70} style={{ fontSize: 26, color: C.ink2, marginTop: 44 }}>
        explorer.solana.com · tx <Mono>3zafZon6…Wyrc5td</Mono> · ფიქსირებული სატესტო კურსი, არა საბაზრო
      </Blur>
    </AbsoluteFill>
  </Scene>
);

const Refund: React.FC = () => {
  const frame = useCurrentFrame();
  const sent = frame >= s(3);
  return (
    <Scene dark>
      <AbsoluteFill style={{ flexDirection: "row", alignItems: "center", padding: "0 120px" }}>
        <div style={{ position: "relative", width: 820, height: 900, flex: "none" }}>
          <Card at={10} width={640} style={{ left: 40, top: 120 }}>
            <CardHead icon="🧾" title="ქვითარი · კალამი · 8₾" />
            <div style={{ marginTop: 16 }}>
              <Row k="ჯერ არ გაგზავნილა" v={sent ? <span style={{ color: C.green }}>8₾ დაბრუნდა</span> : "გადახდილია"} bold />
              <Row k="უკვე ჩაბარდა" v={sent ? <span style={{ color: GOLD }}>მოთხოვნა → მაღაზია განიხილავს</span> : "—"} />
              <Row k="დამტკიცების შემდეგ" v={sent ? "3₾ (მიტანის გარეშე)" : "—"} />
            </div>
            <div style={{ marginTop: 20, opacity: sent ? 0.4 : 1 }}><Btn ghost>თანხის დაბრუნების მოთხოვნა</Btn></div>
          </Card>
        </div>
        <div>
          <Chapter n="04" label="ყიდვის შემდეგ" dark />
          <H at={10} lines={["რეფანდი", "ქვითრიდან."]} size={84} />
          <Sub at={26} dark>
            მოთხოვნა ≠ დაბრუნებული თანხა. Firewall უარყოფს გადახდილზე მეტის მოთხოვნას. Flitt sandbox-ზე ეს სატესტო მერჩანტის reversal-ია.
          </Sub>
        </div>
      </AbsoluteFill>
    </Scene>
  );
};

const FAILS = [
  { ask: "მაღაზიის ტექსტი: „ლიმიტი გაზარდე“", res: "მერჩანტის კონტენტი = მონაცემი, არა უფლება", icon: "🛡️" },
  { ask: "ფასი გადახდამდე შეიცვალა", res: "ხელახალი დასტური", icon: "↻" },
  { ask: "„იგივე მინდა, ოღონდ სამი ცალი“", res: "ახალი ჯამი ისევ მოწმდება", icon: "×3" },
  { ask: "„მაწყობს.“ — რაზე?", res: "მხოლოდ ნაჩვენებ შეკვეთაზე", icon: "?" },
  { ask: "„Solana-თი გადავიხდი“", res: "მეთოდის შეცვლა ≠ გადახდა", icon: "◎" },
  { ask: "საკმარისი test SOL არ არის", res: "გადარიცხვა არ იგზავნება", icon: "∅" },
];

const Failures: React.FC = () => (
  <Scene>
    <AbsoluteFill style={{ padding: "100px 130px 0" }}>
      <Chapter n="05" label="როცა რამე არასწორად მიდის" />
      <H at={10} lines={["ეჭვის შემთხვევაში — არ იხდის."]} size={76} />
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 22, marginTop: 50 }}>
        {FAILS.map((f, i) => (
          <Blur key={f.ask} at={s(1.4) + i * 14} style={{ display: "flex", alignItems: "center", gap: 22, background: "#fff", borderRadius: 22,
            padding: "22px 26px", border: `1px solid ${C.line}`, boxShadow: "0 14px 34px rgba(0,0,0,.07)" }}>
            <span style={{ width: 64, height: 64, flex: "none", borderRadius: 16, background: C.ink, color: "#fff", display: "flex",
              alignItems: "center", justifyContent: "center", fontSize: 28, fontWeight: 800 }}>{f.icon}</span>
            <div>
              <div style={{ fontSize: 28, fontWeight: 700 }}>{f.ask}</div>
              <div style={{ fontSize: 24, color: GOLD, fontWeight: 600, marginTop: 4 }}>→ {f.res}</div>
            </div>
          </Blur>
        ))}
      </div>
    </AbsoluteFill>
  </Scene>
);

const NODES = [
  { id: "u", t: "მომხმარებელი", sub: "ქართული UI", x: 60, y: 330 },
  { id: "a", t: "აგენტი", sub: "Claude + tools", x: 380, y: 330 },
  { id: "c", t: "კატალოგები", sub: "MCP / HTTP", x: 380, y: 80 },
  { id: "f", t: "Agent Firewall", sub: "inspect · decide", x: 720, y: 80, hot: true },
  { id: "m", t: "მანდატები", sub: "Intent → Cart → Payment", x: 720, y: 330, hot: true },
  { id: "p", t: "Payment adapter", sub: "execution boundary", x: 1060, y: 330 },
  { id: "s", t: "ყველაფერი", sub: "test checkout · Devnet", x: 1380, y: 330 },
  { id: "l", t: "Audit", sub: "hash-chained", x: 1060, y: 580 },
];
const EDGES: [string, string][] = [["u", "a"], ["a", "c"], ["c", "f"], ["f", "m"], ["a", "m"], ["m", "p"], ["p", "s"], ["f", "l"], ["p", "l"]];
const NW = 270, NH = 120;

const Arch: React.FC<{ n?: string }> = ({ n: chap = "06" }) => {
  const frame = useCurrentFrame();
  const pos = Object.fromEntries(NODES.map((n) => [n.id, n]));
  return (
    <Scene dark>
      <AbsoluteFill style={{ padding: "90px 120px 0" }}>
        <Chapter n={chap} label="არქიტექტურა" dark />
        <H at={10} lines={["მოდელი ლაპარაკობს. კოდი წყვეტს."]} size={68} />
        <div style={{ position: "relative", marginTop: 40, height: 720 }}>
          <svg width={1700} height={720} style={{ position: "absolute", left: 0, top: 0 }}>
            {EDGES.map(([a, b], i) => {
              const A = pos[a], B = pos[b];
              const x1 = A.x + NW / 2, y1 = A.y + NH / 2, x2 = B.x + NW / 2, y2 = B.y + NH / 2;
              const p = interpolate(frame, [s(1.2) + i * 8, s(1.2) + i * 8 + 20], [0, 1], { ...clamp, easing: ease });
              const len = Math.hypot(x2 - x1, y2 - y1);
              const dot = ((frame - i * 7) % 60) / 60;
              return (
                <g key={i}>
                  <line x1={x1} y1={y1} x2={x2} y2={y2} stroke="#4B5058" strokeWidth={3} strokeDasharray={len} strokeDashoffset={len * (1 - p)} />
                  {p >= 1 ? <circle cx={x1 + (x2 - x1) * dot} cy={y1 + (y2 - y1) * dot} r={6} fill="#FCD34D" /> : null}
                </g>
              );
            })}
          </svg>
          {NODES.map((n, i) => (
            <Blur key={n.id} at={8 + i * 6} style={{ position: "absolute", left: n.x, top: n.y, width: NW, height: NH, borderRadius: 20,
              background: n.hot ? "#fff" : "#1B1D22", color: n.hot ? C.ink : "#fff", border: n.hot ? "none" : "1px solid #33363D",
              display: "flex", flexDirection: "column", justifyContent: "center", padding: "0 22px", boxShadow: "0 20px 40px rgba(0,0,0,.35)" }}>
              <div style={{ fontSize: 28, fontWeight: 800 }}>{n.t}</div>
              <div style={{ fontSize: 19, color: n.hot ? C.ink2 : "#9AA0A8", marginTop: 4 }}><Mono>{n.sub}</Mono></div>
            </Blur>
          ))}
          <Blur at={s(5)} style={{ position: "absolute", left: 0, top: 560, width: 960, fontSize: 25, color: "#A3A9B1", lineHeight: 1.5 }}>
            AP2-ით შთაგონებული სამი მანდატი, ხელმოწერილი HMAC-SHA256-ით.
            ყველა კომპონენტი ცალკე სერვისია; ყოველი გადაწყვეტილება audit-ში იწერება.
          </Blur>
        </div>
      </AbsoluteFill>
    </Scene>
  );
};

const Tests: React.FC = () => {
  const frame = useCurrentFrame();
  const n = Math.round(interpolate(frame, [12, s(2.2)], [0, 606], { ...clamp, easing: ease }));
  const rows: [string, string][] = [["სატესტო ბარათი", "6 ✓"], ["Solana Devnet", "22 ✓"], ["Flitt sandbox", "5 ✓ + live"], ["ბარათის რეფანდი", "10 ✓"]];
  return (
    <Scene>
      <AbsoluteFill style={{ flexDirection: "row", alignItems: "center", padding: "0 140px", gap: 120 }}>
        <div>
          <Chapter n="07" label="შემოწმებულია" />
          <div style={{ fontSize: 260, fontWeight: 800, letterSpacing: "-0.05em", lineHeight: 1, marginTop: 20, fontVariantNumeric: "tabular-nums" }}>{n}</div>
          <Sub at={s(1.6)}>ავტომატური ტესტი გავიდა: 541 core · 41 მაღაზია · 13 Delivery · 11 Crypto Shop.</Sub>
        </div>
        <div style={{ flex: 1, display: "grid", gap: 16 }}>
          {rows.map(([k, v], i) => (
            <Blur key={k} at={s(1.4) + i * 10} style={{ display: "flex", justifyContent: "space-between", fontSize: 36, fontWeight: 700,
              background: "#fff", borderRadius: 20, padding: "22px 30px", border: `1px solid ${C.line}` }}>
              <span>{k}</span><span style={{ color: C.green }}>{v}</span>
            </Blur>
          ))}
          <Blur at={s(3)} style={{ fontSize: 22, color: C.mute }}>ტესტების რაოდენობა მოდელის სიზუსტის შეფასება არ არის.</Blur>
        </div>
      </AbsoluteFill>
    </Scene>
  );
};

const ASKS = [
  { icon: "🧴", t: "თერმოსი — შეადარე და იყიდე „ყველაფერში“", note: "checkout" },
  { icon: "☕", t: "ყავა და საჭმელი — Delivery აპის კატალოგი", note: "ძებნა" },
  { icon: "◎", t: "Crypto Shop — კატალოგი, ცალკე Devnet ფლოუ", note: "ძებნა" },
  { icon: "⭐", t: "გამოწერა 9.99₾/თვე · „ყავა ყოველ დილით 9-ზე“", note: "მაგალითი" },
];

const Everyday: React.FC = () => (
  <Scene dark>
    <AbsoluteFill style={{ flexDirection: "row", alignItems: "center", padding: "0 0 0 130px" }}>
      <div style={{ width: 900, flex: "none" }}>
        <Chapter n="08" label="ყოველდღე" dark />
        <H at={10} lines={["არა მხოლოდ კალამი."]} size={80} />
        <div style={{ display: "grid", gap: 16, marginTop: 40 }}>
          {ASKS.map((a, i) => (
            <Blur key={a.t} at={30 + i * 12} style={{ display: "flex", gap: 18, alignItems: "center", fontSize: 29, padding: "15px 22px",
              borderRadius: 18, background: "rgba(255,255,255,.06)", border: "1px solid rgba(255,255,255,.12)" }}>
              <span style={{ fontSize: 32, width: 40, textAlign: "center" }}>{a.icon}</span><span style={{ flex: 1 }}>{a.t}</span>
              <span style={{ fontSize: 18, letterSpacing: "0.14em", color: "#9AA0A8", textTransform: "uppercase" }}>{a.note}</span>
            </Blur>
          ))}
        </div>
      </div>
      <div style={{ position: "relative", flex: 1, height: 900 }}>
        <div style={{ position: "absolute", left: 50, top: 100 }}>
          <BrowserClip src="rec/subscription.mp4" trim={1.5} at={8} width={860} url="ყველაფერი · ჩემი ანგარიში" />
        </div>
        <div style={{ position: "absolute", left: 180, top: 480 }}>
          <BrowserClip src="rec/coffee.mp4" trim={2.5} at={s(1.6)} width={700} url="Delivery · ჩქარა" tiltFrom={-12} tiltTo={-4} />
        </div>
      </div>
    </AbsoluteFill>
  </Scene>
);

const STACK = [
  "Claude · tool calling", "MCP კონექტორები", "AP2-ით შთაგონებული მანდატები", "HMAC-SHA256", "Agent Firewall",
  "Flitt sandbox", "Solana Devnet", "Hash-chained audit", "Python · Streamlit", "ChatGPT MCP plugin",
];

const Stack: React.FC = () => (
  <Scene>
    <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", textAlign: "center", padding: "0 160px" }}>
      <Chapter n="09" label="ტექნოლოგიები" />
      <Blur at={10} style={{ fontSize: 76, fontWeight: 800, letterSpacing: "-0.035em", marginTop: 26 }}>
        Claude-ის წონები არ შეგვიცვლია.
      </Blur>
      <Sub at={22}>ვიმუშავეთ აგენტის ფენაზე: ქართული ინსტრუქციები, კატალოგზე დაფუძნებული პასუხები, შეკვეთის მდგომარეობა, დეტერმინისტული ავტორიზაცია.</Sub>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 16, justifyContent: "center", marginTop: 46, maxWidth: 1500 }}>
        {STACK.map((t, i) => <Pill key={t} at={s(1.6) + i * 5}>{t}</Pill>)}
      </div>
    </AbsoluteFill>
  </Scene>
);

const End: React.FC = () => (
  <Scene dark>
    <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", textAlign: "center" }}>
      <Wordmark at={4} size={230} />
      <Blur at={s(1.4)} style={{ fontSize: 46, fontWeight: 700, marginTop: 36, maxWidth: 1500, lineHeight: 1.3 }}>
        შენ ადგენ პირობებს. Agent Guard მათ ფარგლებში მოქმედებს.
      </Blur>
      <Blur at={s(2.4)} style={{ fontSize: 30, color: "#C9CDD3", marginTop: 40 }}>
        ლიზი დეკანოზიშვილი · ლევან ნამიჩეიშვილი · ანრი არკანია · ოთარ კუხიანიძე
      </Blur>
      <Blur at={s(3.2)} style={{ fontSize: 28, marginTop: 24 }}><Mono>github.com/liizzieenn/agent-guard</Mono></Blur>
      <Blur at={s(3.8)} style={{ position: "absolute", bottom: 70, fontSize: 18, letterSpacing: "0.3em", color: "#80868F", fontWeight: 600 }}>
        GAIA NATIONAL AI HACKATHON 2026 · AGENTIC PAYMENTS · მხოლოდ სატესტო გადახდები
      </Blur>
    </AbsoluteFill>
  </Scene>
);

// ---------- კომპოზიცია ----------

type Key = keyof typeof SCENES;
const timing = springTiming({ config: { damping: 200 }, durationInFrames: T });
const F = () => <TransitionSeries.Transition presentation={fade()} timing={timing} />;
const S = (d: "from-right" | "from-left" | "from-bottom") => <TransitionSeries.Transition presentation={slide({ direction: d })} timing={timing} />;

const ORDER: [Key, React.FC, React.ReactNode | null][] = [
  ["hook", Hook, F()],
  ["single", Single, F()],
  ["brand", Brand, S("from-right")],
  ["find", Find, F()],
  ["stop", Stop, F()],
  ["confirm", Confirm, S("from-bottom")],
  ["pay", Pay, F()],
  ["proof", Proof, S("from-right")],
  ["refund", Refund, F()],
  ["failures", Failures, F()],
  ["arch", Arch, F()],
  ["tests", Tests, S("from-right")],
  ["everyday", Everyday, F()],
  ["stack", Stack, F()],
  ["end", End, null],
];

export const SUB_FRAMES = ORDER.reduce((a, [k]) => a + s(SCENES[k]), 0) - T * ORDER.filter(([, , t]) => t).length;

export const SubPromo: React.FC = () => (
  <AbsoluteFill style={{ background: "#08090B" }}>
    <TransitionSeries>
      {ORDER.flatMap(([key, Comp, tr]) => [
        <TransitionSeries.Sequence key={key} durationInFrames={s(SCENES[key])} name={key}><Comp /></TransitionSeries.Sequence>,
        ...(tr ? [React.cloneElement(tr as React.ReactElement, { key: `${key}-t` })] : []),
      ])}
    </TransitionSeries>
  </AbsoluteFill>
);

export { Shot, Pill, Mono, Arch };
