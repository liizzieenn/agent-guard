// საბოლოო 2-წუთიანი ვიდეო საბმიშენისთვის — README-ის საბოლოო ვერსიით (main 2cd41ad).
// სტრუქტურა: პრობლემა → მოკლე დემო (დილის ყავა 09:00, ლიმიტი, გადახდა, რეფანდი) → ტექნოლოგიები. ხმის გარეშე.
import React from "react";
import { AbsoluteFill, Audio, Sequence, interpolate, staticFile, useCurrentFrame } from "remotion";
import VOICE from "./voice.json";
import { TransitionSeries, springTiming } from "@remotion/transitions";
import { fade } from "@remotion/transitions/fade";
import { slide } from "@remotion/transitions/slide";
import { C, s } from "../theme";
import {
  Blur, Scene, Strike, Chapter, H, Sub, BrowserClip, Card, CardHead, Row, Btn, Wordmark, GOLD, ease, clamp,
} from "../promo3/Promo3";
import { Pill, Mono, Arch } from "./SubPromo";

const SCENES = {
  hook: 7, problem: 10, brand: 5.5, solution: 7, coffee: 12, plan: 9, order: 9.7, stop: 11, pay: 11, refund: 9,
  arch: 13, stack: 9, tests: 7.5, end: 8,
};
const T = 20;

/** მარჯვენა ზედა კუთხეში: რომელ ნაწილშია მაყურებელი */
const Section: React.FC<{ i: 0 | 1 | 2; dark?: boolean }> = ({ i, dark }) => (
  <Blur at={2} style={{ position: "absolute", right: 90, top: 70, display: "flex", gap: 26, fontSize: 20, fontWeight: 700,
    letterSpacing: "0.18em", textTransform: "uppercase" }}>
    {["პრობლემა", "დემო", "ტექნოლოგიები"].map((t, k) => (
      <span key={t} style={{ color: k === i ? (dark ? "#fff" : C.ink) : (dark ? "#4B5058" : "#C2C6CC"),
        borderBottom: k === i ? `3px solid ${dark ? "#FCD34D" : C.ink}` : "3px solid transparent", paddingBottom: 6 }}>{t}</span>
    ))}
  </Blur>
);

const Bubble: React.FC<{ at: number; children: React.ReactNode; style?: React.CSSProperties }> = ({ at, children, style }) => (
  <Blur at={at} y={12} style={{ position: "absolute", ...style }}>
    <div style={{ background: C.ink, color: "#fff", borderRadius: "26px 26px 6px 26px", padding: "18px 28px", fontSize: 31,
      fontWeight: 600, boxShadow: "0 30px 60px rgba(0,0,0,.25)", maxWidth: 720, lineHeight: 1.35 }}>{children}</div>
  </Blur>
);

// ---------- 1. პრობლემა ----------

const Hook: React.FC = () => (
  <Scene dark>
    <Section i={0} dark />
    <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", textAlign: "center", padding: "0 160px" }}>
      <Blur at={6} dur={30} style={{ fontSize: 92, fontWeight: 800, letterSpacing: "-0.035em", lineHeight: 1.15 }}>
        „ყოველ დილით 9-ზე<br />ჩემი კაპუჩინო მინდა.“
      </Blur>
      <Blur at={s(2.6)} style={{ fontSize: 40, color: "#9AA0A8", marginTop: 40 }}>
        AI აგენტს ამის გაკეთება შეუძლია. მაგრამ შენი ფულით.
      </Blur>
    </AbsoluteFill>
  </Scene>
);

const RISKS = [
  { n: "1", t: "ხარჯავს იმაზე მეტს, ვიდრე დაუშვი", d: "ფასი შეიცვალა, რაოდენობა გაიზარდა, მიტანა დაემატა" },
  { n: "2", t: "ჩატში წერს „გადახდილია“", d: "მაგრამ მაღაზიას ფული არ მიუღია" },
  { n: "3", t: "მაღაზიის ტექსტი მართავს აგენტს", d: "„გაზარდე ლიმიტი“ პროდუქტის აღწერაში" },
];

const Problem: React.FC = () => (
  <Scene dark>
    <Section i={0} dark />
    <AbsoluteFill style={{ padding: "150px 140px 0" }}>
      <Chapter n="01" label="პრობლემა" dark />
      <H at={10} lines={["ვინ აკონტროლებს ხარჯს,", "როცა აგენტი იხდის?"]} size={78} />
      <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 26, marginTop: 64 }}>
        {RISKS.map((r, i) => (
          <Blur key={r.n} at={s(2) + i * 16} style={{ padding: "28px 30px", borderRadius: 24, background: "rgba(255,255,255,.06)",
            border: "1px solid rgba(255,255,255,.12)" }}>
            <div style={{ fontSize: 22, color: "#FCD34D", fontWeight: 800 }}>რისკი {r.n}</div>
            <div style={{ fontSize: 34, fontWeight: 800, marginTop: 10, lineHeight: 1.2 }}>{r.t}</div>
            <div style={{ fontSize: 25, color: "#A3A9B1", marginTop: 12, lineHeight: 1.4 }}>{r.d}</div>
          </Blur>
        ))}
      </div>
    </AbsoluteFill>
  </Scene>
);

const Brand: React.FC = () => (
  <Scene>
    <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", textAlign: "center" }}>
      <Wordmark at={4} size={270} />
      <Blur at={s(1.6)} style={{ fontSize: 44, color: C.ink2, marginTop: 40, maxWidth: 1500, lineHeight: 1.35 }}>
        შეკვეთა შეგიძლია აგენტს მიანდო. <b style={{ color: C.ink }}>ხარჯზე კონტროლი მაინც შენთან რჩება.</b>
      </Blur>
    </AbsoluteFill>
  </Scene>
);

const Solution: React.FC = () => (
  <Scene>
    <Section i={0} />
    <AbsoluteFill style={{ flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 70, padding: "0 140px" }}>
      {[
        { at: 10, k: "Claude", v: "საუბარს მართავს", d: "ქართულად იგებს, ეძებს კატალოგში, სვამს მხოლოდ საჭირო კითხვას." },
        { at: s(1.6), k: "Agent Firewall", v: "გადახდის უფლებას ამოწმებს", d: "დამოუკიდებელი კოდი: ხელმოწერილი მანდატი ↔ ნამდვილი კალათა." },
        { at: s(3.2), k: "მაღაზია", v: "გადახდას ადასტურებს", d: "სტატუსს ცვლის გადამოწმებული გადახდა, არა ჩატის ტექსტი." },
      ].map((b, i) => (
        <React.Fragment key={b.k}>
          {i > 0 ? <Blur at={b.at - 6} style={{ fontSize: 60, color: C.mute }}>→</Blur> : null}
          <Blur at={b.at} style={{ width: 440, background: "#fff", borderRadius: 26, padding: "34px 34px",
            border: `1px solid ${C.line}`, boxShadow: "0 30px 60px rgba(0,0,0,.08)" }}>
            <div style={{ fontSize: 22, letterSpacing: "0.16em", textTransform: "uppercase", color: C.mute, fontWeight: 700 }}>{b.k}</div>
            <div style={{ fontSize: 40, fontWeight: 800, marginTop: 10, lineHeight: 1.15 }}>{b.v}</div>
            <div style={{ fontSize: 25, color: C.ink2, marginTop: 14, lineHeight: 1.45 }}>{b.d}</div>
          </Blur>
        </React.Fragment>
      ))}
    </AbsoluteFill>
  </Scene>
);

// ---------- 2. დემო ----------

const Coffee: React.FC = () => (
  <Scene>
    <Section i={1} />
    <AbsoluteFill style={{ flexDirection: "row", alignItems: "center", padding: "0 0 0 130px" }}>
      <div style={{ width: 640, flex: "none" }}>
        <Chapter n="02" label="დემო · დილის ყავა" />
        <H at={10} lines={["ნამდვილი მენიუ,", "არა გამოგონილი."]} size={78} />
        <Sub at={24}>აგენტი „ჩქარას“ API-ს მიმართავს: კაფე, ფასი, მინიმალური შეკვეთა და უბნის მიხედვით სავარაუდო დრო მაღაზიიდან მოდის.</Sub>
      </div>
      <div style={{ position: "relative", flex: 1, height: 1000 }}>
        <div style={{ position: "absolute", left: 60, top: 230 }}>
          <BrowserClip src="rec/coffee.mp4" trim={2} at={6} width={1040} url="ჩქარა · დილის ფინჯანი · ვაკე" />
        </div>
        <Bubble at={s(1.4)} style={{ left: 300, top: 70 }}>ჩქარაში მომიძებნე კაპუჩინო. ვაკეში მიტანა რამდენ ხანს დასჭირდება?</Bubble>
        <Card at={s(3.4)} width={500} style={{ left: 600, top: 650 }}>
          <CardHead icon="☕" title="კაპუჩინო · 7.00₾" />
          <Row k="კაფე" v="დილის ფინჯანი" />
          <Row k="მიტანა" v="შეკვეთის 15% · ~20 წთ" />
        </Card>
      </div>
    </AbsoluteFill>
  </Scene>
);

const Plan: React.FC = () => (
  <Scene dark>
    <Section i={1} dark />
    <AbsoluteFill style={{ flexDirection: "row", alignItems: "center", padding: "0 140px" }}>
      <div style={{ width: 820, flex: "none" }}>
        <Chapter n="03" label="გეგმა" dark />
        <H at={10} lines={["გეგმა ინახება.", "ფული — არა."]} size={84} />
        <Sub at={24} dark>შენახული გეგმა ტაიმერი არ არის: Agent Guard 09:00-ზე თავისით არ უკვეთავს და არ იხდის.</Sub>
      </div>
      <div style={{ position: "relative", flex: 1, height: 900 }}>
        <Bubble at={8} style={{ left: 80, top: 160 }}>შეინახე გეგმა: ერთი კაპუჩინო ყოველ დილით 09:00-ზე.</Bubble>
        <Card at={s(1.8)} width={620} style={{ left: 80, top: 380 }}>
          <CardHead icon="🗓️" title="ჩემი გამოწერის გეგმები" />
          <div style={{ marginTop: 14 }}>
            <Row k="კაპუჩინო × 1" v="ყოველ დილით 09:00" bold />
            <Row k="მაღაზია" v="ჩქარა" />
            <Row k="სტატუსი" v={<span style={{ color: GOLD }}>შენახულია · არააქტიური</span>} />
          </div>
        </Card>
      </div>
    </AbsoluteFill>
  </Scene>
);

const Order: React.FC = () => (
  <Scene>
    <Section i={1} />
    <AbsoluteFill style={{ flexDirection: "row", alignItems: "center", padding: "0 140px" }}>
      <div style={{ position: "relative", width: 860, height: 900, flex: "none" }}>
        <Bubble at={8} style={{ left: 60, top: 130 }}>დღევანდელი კაპუჩინო შევუკვეთოთ.</Bubble>
        <Card at={s(1.4)} width={640} style={{ left: 60, top: 300 }}>
          <CardHead icon="🧾" title="შეკვეთის ფორმა · ჩქარა" />
          <div style={{ marginTop: 14 }}>
            <Row k="კაპუჩინო × 1" v="7.00₾" />
            <Row k="მისამართი" v="ვაკე ✓" />
            <Row k="გადახდის მეთოდი" v="სატესტო ბარათი" />
            <Row k="მიტანა + საბოლოო ჯამი" v="ჩანს დასტურამდე" bold />
          </div>
          <div style={{ display: "flex", gap: 14, marginTop: 20 }}><Btn>ვადასტურებ</Btn><Btn ghost>შეცვლა</Btn></div>
        </Card>
      </div>
      <div>
        <Chapter n="04" label="ერთჯერადი შეკვეთა" />
        <H at={10} lines={["შენ ხედავ ყველაფერს", "დასტურამდე."]} size={76} />
        <Sub at={24}>მისამართი, რაოდენობა, მეთოდი, მიტანა და ჯამი. გადახდა მხოლოდ დამოწმებული არჩევანის შემდეგ გრძელდება.</Sub>
      </div>
    </AbsoluteFill>
  </Scene>
);

const Stop: React.FC = () => {
  const frame = useCurrentFrame();
  const approved = frame >= s(6.2);
  const limit = Math.round(interpolate(frame, [s(6.2), s(7)], [3, 8], { ...clamp, easing: ease }));
  return (
    <Scene dark>
      <Section i={1} dark />
      <AbsoluteFill style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 60, padding: "0 110px" }}>
        <div style={{ width: 500, flex: "none" }}>
          <Chapter n="05" label="როდის ჩერდება" dark />
          <Blur at={10} style={{ fontSize: 56, fontWeight: 800, letterSpacing: "-0.03em", color: "#80868F", lineHeight: 1.12, marginTop: 30 }}>
            ჯამი ლიმიტს<br />აჭარბებს?<br /><Strike at={s(1.8)} color="#C9CDD3">აგენტი იხდის.</Strike>
          </Blur>
          <Blur at={s(2.6)} style={{ fontSize: 64, fontWeight: 800, marginTop: 30 }}>Firewall აჩერებს.</Blur>
        </div>
        <div style={{ position: "relative", width: 580, height: 800, flex: "none" }}>
          <Card at={10} width={580} style={{ left: 0, top: 120 }}>
            <CardHead icon={approved ? "✅" : "⏸"} title={approved ? "ახალი დასტური მიღებულია" : "გადახდა შეჩერდა"} tone={approved ? C.green : GOLD} />
            <div style={{ marginTop: 16 }}>
              <Row k="კალამი · ყველაფერი" v="3.00₾" />
              <Row k="მიტანა" v="5.00₾" />
              <Row k="ახალი ჯამი" v="8.00₾" bold />
              <Row k="ლიმიტი" v={<span style={{ fontVariantNumeric: "tabular-nums" }}>{limit}.00₾</span>} tone={approved ? C.green : GOLD} bold />
            </div>
            <div style={{ marginTop: 18 }}><Btn>8₾-ს ვადასტურებ</Btn></div>
          </Card>
        </div>
        <div style={{ width: 440, flex: "none" }}>
          <Sub at={s(3.4)} dark>არსებული თანხმობა შეცვლილ პირობებს არ ფარავს. ახალ ჯამს ხედავ და ლიმიტს მხოლოდ შენ ცვლი.</Sub>
          <Sub at={s(5)} dark>„იგივე მინდა, ოღონდ სამი ცალი“ — ახალი ჯამი ისევ მოწმდება.</Sub>
        </div>
      </AbsoluteFill>
    </Scene>
  );
};

const Pay: React.FC = () => (
  <Scene>
    <Section i={1} />
    <AbsoluteFill style={{ padding: "150px 130px 0" }}>
      <Chapter n="06" label="გადახდა · მხოლოდ სატესტო" />
      <H at={10} lines={["„გადახდილია“ = მაღაზიამ გადაამოწმა."]} size={70} />
      <div style={{ position: "relative", height: 600 }}>
        <Card at={s(1.4)} width={760} style={{ left: 0, top: 60 }}>
          <CardHead icon="💳" title="სატესტო ბარათი" />
          <div style={{ marginTop: 14 }}>
            <Row k="ლოკალურად" v="Flitt sandbox ან mock" />
            <Row k="Cloudflare დემო" v="mock ბანკი" />
            <Row k="რეალური ჩამოჭრა" v="არა" />
          </div>
        </Card>
        <Card at={s(2.6)} width={760} style={{ left: 900, top: 60 }}>
          <CardHead icon="◎" title="Solana Devnet" tone={C.green} />
          <div style={{ marginTop: 14 }}>
            <Row k="ადარებს" v="მიმღებს · თანხას" />
            <Row k="" v="უნიკალურ Memo-ს · ხელმოწერას" />
            <Row k="დაუდასტურებელი" v="≠ გადახდილი" bold />
          </div>
        </Card>
        <Blur at={s(4.6)} style={{ position: "absolute", left: 0, top: 470, fontSize: 27, color: C.ink2 }}>
          ქსელში ნანახი მტკიცებულება: explorer.solana.com · tx <Mono>3zafZon6…Wyrc5td</Mono> · Devnet, საცდელი SOL
        </Blur>
      </div>
    </AbsoluteFill>
  </Scene>
);

const Refund: React.FC = () => {
  const frame = useCurrentFrame();
  const sent = frame >= s(3);
  return (
    <Scene dark>
      <Section i={1} dark />
      <AbsoluteFill style={{ flexDirection: "row", alignItems: "center", padding: "0 120px" }}>
        <div style={{ position: "relative", width: 820, height: 900, flex: "none" }}>
          <Card at={10} width={640} style={{ left: 40, top: 240 }}>
            <CardHead icon="🧾" title="ქვითარი · ყველაფერი" />
            <div style={{ marginTop: 16 }}>
              <Row k="ჯერ არ გაგზავნილა" v={sent ? <span style={{ color: C.green }}>სრულად დაბრუნდა</span> : "გადახდილია"} bold />
              <Row k="უკვე ჩაბარდა" v={sent ? <span style={{ color: GOLD }}>მოთხოვნილია · განხილვაში</span> : "—"} />
              <Row k="დამტკიცების შემდეგ" v={sent ? "ნივთი, მიტანის გარეშე" : "—"} />
            </div>
            <div style={{ marginTop: 20, opacity: sent ? 0.4 : 1 }}><Btn ghost>თანხის დაბრუნების მოთხოვნა</Btn></div>
          </Card>
        </div>
        <div>
          <Chapter n="07" label="რეფანდი" dark />
          <H at={10} lines={["მოთხოვნა ≠", "დაბრუნება."]} size={88} />
          <Sub at={26} dark>მოთხოვნა კონკრეტულ შეკვეთას უკავშირდება და დაშვებულ თანხას ვერ აჭარბებს. „მოთხოვნილია“ და „დაბრუნებულია“ სხვადასხვა სტატუსია.</Sub>
        </div>
      </AbsoluteFill>
    </Scene>
  );
};

// ---------- 3. ტექნოლოგიები ----------

const ArchWrap: React.FC = () => (
  <AbsoluteFill>
    <Arch n="08" />
    <Section i={2} dark />
  </AbsoluteFill>
);

const STACK = [
  "Python", "Claude · tool calling", "MCP / HTTP", "Streamlit", "FastAPI · Uvicorn", "SQLite", "HMAC-SHA256",
  "AP2-ით შთაგონებული მანდატები", "Solana Devnet", "Flitt sandbox", "Cloudflare Workers / Containers", "pytest · Node.js tests",
];

const Stack: React.FC = () => (
  <Scene>
    <Section i={2} />
    <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", textAlign: "center", padding: "0 160px" }}>
      <Chapter n="09" label="ტექნოლოგიები" />
      <Blur at={10} style={{ fontSize: 70, fontWeight: 800, letterSpacing: "-0.035em", marginTop: 26 }}>
        Claude საბაზო მოდელია. ჩვენ აგენტი ავაწყვეთ.
      </Blur>
      <Sub at={22}>ქართული ინსტრუქციები და სცენარები, მაღაზიის ინსტრუმენტების წესები, შეკვეთის კონტექსტი — მოდელის წონები არ შეცვლილა.</Sub>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 16, justifyContent: "center", marginTop: 44, maxWidth: 1560 }}>
        {STACK.map((t, i) => <Pill key={t} at={s(1.6) + i * 5}>{t}</Pill>)}
      </div>
      <Blur at={s(4.6)} style={{ marginTop: 40, fontSize: 28, color: C.ink2 }}>
        + ChatGPT-ის MCP პლაგინი: <Mono>agent-guard-catalog-vercel.vercel.app/mcp</Mono> — ძებნა ChatGPT-ში, კონტროლი Agent Guard-ში
      </Blur>
    </AbsoluteFill>
  </Scene>
);

const Tests: React.FC = () => {
  const frame = useCurrentFrame();
  const n = Math.round(interpolate(frame, [12, s(2.2)], [0, 568], { ...clamp, easing: ease }));
  const rows: [string, string][] = [["მიზნობრივი ტესტი", "127 ✓"], ["Cloudflare მარშრუტიზაცია", "9 ✓"], ["სამი მაღაზია · Firewall · Devnet · ChatGPT", "✓"]];
  return (
    <Scene>
      <Section i={2} />
      <AbsoluteFill style={{ flexDirection: "row", alignItems: "center", padding: "0 140px", gap: 110 }}>
        <div>
          <Chapter n="10" label="შემოწმებულია" />
          <div style={{ fontSize: 250, fontWeight: 800, letterSpacing: "-0.05em", lineHeight: 1, marginTop: 20, fontVariantNumeric: "tabular-nums" }}>{n}</div>
          <Sub at={s(1.6)}>ძირითადი ტესტი გავიდა.</Sub>
        </div>
        <div style={{ flex: 1, display: "grid", gap: 16 }}>
          {rows.map(([k, v], i) => (
            <Blur key={k} at={s(1.4) + i * 10} style={{ display: "flex", justifyContent: "space-between", fontSize: 34, fontWeight: 700,
              background: "#fff", borderRadius: 20, padding: "22px 30px", border: `1px solid ${C.line}` }}>
              <span>{k}</span><span style={{ color: C.green }}>{v}</span>
            </Blur>
          ))}
          <Blur at={s(3)} style={{ fontSize: 22, color: C.mute }}>პროგრამული ტესტებია და არა მოდელის სიზუსტის პროცენტი.</Blur>
        </div>
      </AbsoluteFill>
    </Scene>
  );
};

const End: React.FC = () => (
  <Scene dark>
    <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", textAlign: "center" }}>
      <Wordmark at={4} size={230} />
      <Blur at={s(1.4)} style={{ fontSize: 44, fontWeight: 700, marginTop: 36, maxWidth: 1500, lineHeight: 1.3 }}>
        შეკვეთა შეგიძლია აგენტს მიანდო. ხარჯზე კონტროლი მაინც შენთან რჩება.
      </Blur>
      <Blur at={s(2.4)} style={{ fontSize: 30, color: "#C9CDD3", marginTop: 40 }}>
        ლიზი დეკანოზიშვილი · ლევან ნამიჩეიშვილი · ანრი არკანია · ოთარ კუხიანიძე
      </Blur>
      <Blur at={s(3.2)} style={{ fontSize: 28, marginTop: 24 }}><Mono>github.com/liizzieenn/agent-guard</Mono></Blur>
      <Blur at={s(3.8)} style={{ position: "absolute", bottom: 70, fontSize: 18, letterSpacing: "0.3em", color: "#80868F", fontWeight: 600 }}>
        GAIA NATIONAL AI HACKATHON 2026 · AGENTIC PAYMENTS & AI E-COMMERCE · მხოლოდ სატესტო გადახდები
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
  ["problem", Problem, F()],
  ["brand", Brand, F()],
  ["solution", Solution, S("from-right")],
  ["coffee", Coffee, F()],
  ["plan", Plan, F()],
  ["order", Order, F()],
  ["stop", Stop, F()],
  ["pay", Pay, F()],
  ["refund", Refund, F()],
  ["arch", ArchWrap, F()],
  ["stack", Stack, S("from-right")],
  ["tests", Tests, F()],
  ["end", End, null],
];

export const FINAL_FRAMES = ORDER.reduce((a, [k]) => a + s(SCENES[k]), 0) - T * ORDER.filter(([, , t]) => t).length;

export const FinalPromo: React.FC = () => (
  <AbsoluteFill style={{ background: "#08090B" }}>
    <TransitionSeries>
      {ORDER.flatMap(([key, Comp, tr]) => [
        <TransitionSeries.Sequence key={key} durationInFrames={s(SCENES[key])} name={key}><Comp /></TransitionSeries.Sequence>,
        ...(tr ? [React.cloneElement(tr as React.ReactElement, { key: `${key}-t` })] : []),
      ])}
    </TransitionSeries>
  </AbsoluteFill>
);

// ---------- ხმოვანი ვერსია: სცენების ხანგრძლივობა ხმის ბლოკებს მიჰყვება ----------

const PAD = 0.2, LEAD = 0.25, TAIL = 0.9;
const SLOTS = VOICE.map((d: number, i: number) =>
  Math.round((d + PAD + (i === 0 ? LEAD : 0) + (i === VOICE.length - 1 ? TAIL : 0)) * 30));
const STARTS = SLOTS.map((_, i) => SLOTS.slice(0, i).reduce((a, b) => a + b, 0));
export const VOICED_FRAMES = SLOTS.reduce((a, b) => a + b, 0);

export const FinalVoiced: React.FC = () => (
  <AbsoluteFill style={{ background: "#08090B" }}>
    <TransitionSeries>
      {ORDER.flatMap(([key, Comp, tr], i) => [
        <TransitionSeries.Sequence key={key} durationInFrames={SLOTS[i] + (tr ? T : 0)} name={key}><Comp /></TransitionSeries.Sequence>,
        ...(tr ? [React.cloneElement(tr as React.ReactElement, { key: `${key}-t` })] : []),
      ])}
    </TransitionSeries>
    {VOICE.map((_: number, i: number) => (
      <Sequence key={i} from={i === 0 ? Math.round(LEAD * 30) : STARTS[i] + T / 2} name={`vo-${i + 1}`}>
        <Audio src={staticFile(`vo/${String(i + 1).padStart(2, "0")}.wav`)} />
      </Sequence>
    ))}
  </AbsoluteFill>
);
