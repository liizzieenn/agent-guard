// 2-წუთიანი ვიდეო შერჩევის ეტაპისთვის. სამი სავალდებულო ნაწილი ცალკე თავებადაა:
// ① რა პრობლემას წყვეტს · ② მოკლე დემო · ③ ტექნოლოგიები. ზემოთ ზოლი ყოველთვის აჩვენებს მიმდინარე ნაწილს.
import React from "react";
import { AbsoluteFill, OffthreadVideo, Series, interpolate, staticFile, useCurrentFrame } from "remotion";
import { TransitionSeries, linearTiming } from "@remotion/transitions";
import { fade } from "@remotion/transitions/fade";
import { Blur, Chapter, Float, Notice, Phone, Scene, clamp, ease, s, useF, useSpring } from "./kit";
import { Brand, End, Intro, Problem, Proof, Rewind, SmsBad, SmsGood } from "./Promo";
import { SHOP_SCENE_FRAMES, ShopStory } from "./Story";
import { C, FONT } from "./theme";
import { DEMO_SECONDS, DEMO_VIDEO, STEPS } from "./demo.config";

const PARTS = ["პრობლემა", "დემო", "ტექნოლოგიები"];
const T = 10; // fade კადრებში

// ---------- საერთო ----------

const Rail: React.FC<{ part: number; dark: boolean }> = ({ part, dark }) => (
  <div style={{ position: "absolute", top: 40, left: 0, right: 0, display: "flex", justifyContent: "center", gap: 14,
    fontFamily: FONT, zIndex: 10 }}>
    {PARTS.map((label, i) => {
      const on = i + 1 === part;
      return (
        <div key={label} style={{ display: "flex", alignItems: "center", gap: 12, padding: "12px 26px", borderRadius: 40,
          fontSize: 24, fontWeight: 700, letterSpacing: "0.02em",
          background: on ? (dark ? "#fff" : C.ink) : dark ? "rgba(255,255,255,.08)" : "rgba(11,12,15,.06)",
          color: on ? (dark ? C.ink : "#fff") : dark ? "#7C828C" : C.mute }}>
          <span style={{ fontVariantNumeric: "tabular-nums" }}>{i + 1}</span>{label}
        </div>
      );
    })}
  </div>
);

const ChapterCard: React.FC<{ n: number; title: string; sub: string }> = ({ n, title, sub }) => (
  <Scene dark zoom={0.04}>
    <AbsoluteFill style={{ justifyContent: "center", padding: "0 200px" }}>
      <Blur at={2} style={{ fontSize: 40, fontWeight: 700, color: "#7C828C", fontVariantNumeric: "tabular-nums" }}>
        <span style={{ color: "#fff" }}>0{n}</span> / 03
      </Blur>
      <Blur at={8} dur={20} style={{ fontSize: 170, fontWeight: 800, letterSpacing: "-0.045em", lineHeight: 1.05, marginTop: 18 }}>
        {title}
      </Blur>
      <Blur at={18} style={{ fontSize: 44, color: "#9AA0A8", marginTop: 26 }}>{sub}</Blur>
    </AbsoluteFill>
  </Scene>
);

// ---------- ① პრობლემა: ქართული კონტექსტი ----------

const CONTEXT: { big: string; text: string }[] = [
  { big: "AP2 · ACP · UCP", text: "გლობალური პროტოკოლები Stripe-ზე, Visa-სა და Mastercard-ზეა მორგებული. ქართული მაღაზიები ადგილობრივ ბანკებს იყენებენ." },
  { big: "3.5 მლრდ ₾", text: "საქართველოს ელ-კომერცია 2024 წელს. აგენტები ამ ბაზარზეც მოვლენ." },
  { big: "4 კითხვა", text: "რისი ყიდვა შეუძლია აგენტს? ვინ მანიპულირებს? რომელ ბანკზე იხდის? რა ხდება, როცა რაღაც არასწორად მიდის?" },
];

const Context: React.FC = () => (
  <Scene>
    <AbsoluteFill style={{ padding: "170px 180px 0" }}>
      <Chapter n="1" label="ქართული კონტექსტი" />
      <div style={{ display: "grid", gap: 46, marginTop: 56 }}>
        {CONTEXT.map((c, i) => (
          <Blur key={c.big} at={10 + i * 22} style={{ display: "grid", gridTemplateColumns: "560px 1fr", alignItems: "center", gap: 60 }}>
            <div style={{ fontSize: 72, fontWeight: 800, letterSpacing: "-0.04em" }}>{c.big}</div>
            <div style={{ fontSize: 40, color: C.ink2, lineHeight: 1.35 }}>{c.text}</div>
          </Blur>
        ))}
      </div>
    </AbsoluteFill>
  </Scene>
);

// ---------- ② დემო ----------

const StepTag: React.FC<{ n: string; fail?: boolean; dark?: boolean }> = ({ n, fail, dark }) => (
  <div style={{ width: 84, height: 84, borderRadius: 42, display: "grid", placeItems: "center", fontSize: 44, fontWeight: 800,
    flex: "none", background: fail ? C.red : dark ? "#fff" : C.ink, color: fail ? "#fff" : dark ? C.ink : "#fff" }}>{n}</div>
);

const StepScreen: React.FC<{ step: number; img: string; full?: boolean }> = ({ step, img, full }) => {
  const st = STEPS[step];
  return (
    <Scene zoom={0.03}>
      <AbsoluteFill style={{ padding: "190px 0 0 150px" }}>
        <Blur at={2} style={{ display: "flex", gap: 30, alignItems: "center", width: full ? 620 : 760 }}>
          <StepTag n={st.n} />
          <div style={{ fontSize: 60, fontWeight: 800, letterSpacing: "-0.03em", lineHeight: 1.1 }}>{st.title}</div>
        </Blur>
        <Blur at={10} style={{ fontSize: 38, color: C.ink2, lineHeight: 1.4, marginTop: 30, width: full ? 620 : 700 }}>{st.note}</Blur>
      </AbsoluteFill>
      <Float src={img} width={full ? 1100 : 740} at={6}
        style={full ? { left: 760, top: 250 } : { left: 1020, top: 180 }} />
    </Scene>
  );
};

const Failure: React.FC = () => {
  const st = STEPS[STEPS.length - 1];
  const ok = ["ფული არ ჩამოიჭრა", "აგენტი ხელახლა არ ცდილობს (RETRY_AFTER_DECLINE)", "ყველაფერი audit log-შია"];
  return (
    <Scene dark>
      <AbsoluteFill style={{ flexDirection: "row", alignItems: "center", padding: "60px 160px 0", gap: 120 }}>
        <div style={{ flex: 1 }}>
          <Blur at={2} style={{ display: "flex", gap: 30, alignItems: "center" }}>
            <StepTag n="!" fail />
            <div style={{ fontSize: 30, letterSpacing: "0.2em", color: "#9AA0A8", fontWeight: 700 }}>ჩავარდნის სცენარი</div>
          </Blur>
          <Blur at={10} style={{ fontSize: 112, fontWeight: 800, letterSpacing: "-0.04em", marginTop: 30 }}>{st.title.split(": ")[1]}.</Blur>
          <div style={{ display: "grid", gap: 20, marginTop: 40 }}>
            {ok.map((t, i) => (
              <Blur key={t} at={40 + i * 14} style={{ fontSize: 40, display: "flex", gap: 20 }}>
                <span style={{ color: "#34D399" }}>✓</span>{t}
              </Blur>
            ))}
          </div>
        </div>
        <Phone at={0} tone="bad">
          <Notice at={14} tone="bad" title="ბანკი · სატესტო" body={<>გადახდა <b>უარყოფილია</b><br />არასაკმარისი თანხა</>} />
        </Phone>
      </AbsoluteFill>
    </Scene>
  );
};

const CaptionOverlay: React.FC = () => {
  const f = useCurrentFrame();
  const t = f / 30;
  const i = STEPS.reduce((acc, st, k) => (t >= st.at ? k : acc), 0);
  const st = STEPS[i];
  const local = f - s(st.at);
  const p = interpolate(local, [0, 10], [0, 1], { ...clamp, easing: ease });
  return (
    <div style={{ position: "absolute", left: 60, bottom: 60, display: "flex", gap: 24, alignItems: "center",
      padding: "22px 36px 22px 22px", borderRadius: 60, background: "rgba(11,12,15,.88)", color: "#fff", fontFamily: FONT,
      opacity: p, transform: `translateY(${(1 - p) * 30}px)`, boxShadow: "0 20px 60px rgba(0,0,0,.4)" }}>
      <StepTag n={st.n} fail={st.fail} dark />
      <div>
        <div style={{ fontSize: 38, fontWeight: 800 }}>{st.title}</div>
        <div style={{ fontSize: 26, color: "#B6BBC3", marginTop: 4 }}>{st.note}</div>
      </div>
    </div>
  );
};

const DemoRecorded: React.FC = () => (
  <AbsoluteFill style={{ background: "#000" }}>
    <OffthreadVideo src={staticFile(DEMO_VIDEO as string)} muted />
    <CaptionOverlay />
  </AbsoluteFill>
);

const SCREENS: [number, string, boolean][] = [
  [1, "ui/intent_full.png", true], [2, "ui/blocked.png", false], [3, "ui/ask.png", false], [4, "ui/paid_full.png", true],
];
const ANIM = { brand: 90, shop: SHOP_SCENE_FRAMES, screen: 165, sms: 156, fail: 190 };
const ANIM_FRAMES = ANIM.brand + ANIM.shop + ANIM.screen * SCREENS.length + ANIM.sms + ANIM.fail;

const DemoAnimated: React.FC = () => (
  <Series>
    <Series.Sequence durationInFrames={ANIM.brand}><Brand /></Series.Sequence>
    <Series.Sequence durationInFrames={ANIM.shop}><ShopStory guarded /></Series.Sequence>
    {SCREENS.map(([step, img, full]) => (
      <Series.Sequence key={img} durationInFrames={ANIM.screen}><StepScreen step={step} img={img} full={full} /></Series.Sequence>
    ))}
    <Series.Sequence durationInFrames={ANIM.sms}><SmsGood /></Series.Sequence>
    <Series.Sequence durationInFrames={ANIM.fail}><Failure /></Series.Sequence>
  </Series>
);

const DEMO_FRAMES = DEMO_VIDEO ? s(DEMO_SECONDS) : ANIM_FRAMES;
const Demo: React.FC = () => (DEMO_VIDEO ? <DemoRecorded /> : <DemoAnimated />);

// ---------- ③ ტექნოლოგიები ----------

const BOXES: { t: string; d: string; hot?: boolean }[] = [
  { t: "Shopping Agent", d: "Claude · tool calling · ქართულად" },
  { t: "Merchants", d: "MCP სერვერები · 4 მაღაზია" },
  { t: "Mandate service", d: "AP2-სტილი · Intent → Cart → Payment · HMAC" },
  { t: "Agent Firewall", d: "inspect · decide · human-in-the-loop", hot: true },
  { t: "Payment adapter", d: "TBC Checkout · mock / sandbox · callback · refund" },
];
const STACK = ["Python 3.11", "FastAPI", "MCP Python SDK", "Pydantic v2", "Claude API", "TBC Checkout API", "Streamlit", "SQLite", "Solana devnet"];

const Box: React.FC<{ i: number; b: (typeof BOXES)[number] }> = ({ i, b }) => {
  const p = useSpring(8 + i * 9, 18, 110);
  return (
    <div style={{ flex: 1, padding: "30px 26px", borderRadius: 26, minHeight: 230,
      background: b.hot ? C.ink : "#fff", color: b.hot ? "#fff" : C.ink,
      border: `2px solid ${b.hot ? C.ink : C.line}`, boxShadow: "0 24px 60px rgba(11,12,15,.08)",
      opacity: Math.min(1, p * 1.3), transform: `translateY(${(1 - p) * 60}px)` }}>
      <div style={{ fontSize: 22, color: b.hot ? "#9AA0A8" : C.mute, fontWeight: 700 }}>0{i + 1}</div>
      <div style={{ fontSize: 36, fontWeight: 800, letterSpacing: "-0.02em", marginTop: 10 }}>{b.t}</div>
      <div style={{ fontSize: 25, marginTop: 14, lineHeight: 1.35, color: b.hot ? "#D1D5DB" : C.ink2 }}>{b.d}</div>
    </div>
  );
};

const Arch: React.FC = () => {
  const f = useF();
  const audit = interpolate(f, [70, 90], [0, 1], { ...clamp, easing: ease });
  return (
    <Scene zoom={0.02}>
      <AbsoluteFill style={{ padding: "160px 110px 0" }}>
        <Chapter n="3" label="სისტემის დიზაინი" />
        <Blur at={4} style={{ fontSize: 60, fontWeight: 800, letterSpacing: "-0.03em", marginTop: 26 }}>
          აგენტს გადახდის უფლება არ აქვს. ყოველ ნაბიჯს დამოუკიდებელი Firewall ამოწმებს.
        </Blur>
        <div style={{ display: "flex", gap: 18, alignItems: "stretch", marginTop: 50 }}>
          {BOXES.map((b, i) => <Box key={b.t} i={i} b={b} />)}
        </div>
        <div style={{ marginTop: 18, padding: "20px 30px", borderRadius: 22, background: "rgba(5,150,105,.08)",
          border: `2px solid rgba(5,150,105,.35)`, fontSize: 28, fontWeight: 700, color: C.green,
          opacity: audit, transform: `translateY(${(1 - audit) * 20}px)` }}>
          Audit log · hash-chain · ყველა ქმედება, ყველა უარი, ყველა დასტური
        </div>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 14, marginTop: 40 }}>
          {STACK.map((t, i) => (
            <Blur key={t} at={110 + i * 5} style={{ padding: "12px 24px", borderRadius: 30, border: `2px solid ${C.line}`,
              fontSize: 26, fontWeight: 600, background: "#fff" }}>{t}</Blur>
          ))}
        </div>
      </AbsoluteFill>
    </Scene>
  );
};

// ---------- კომპოზიცია ----------

type Seg = { key: string; part: 0 | 1 | 2 | 3; dark: boolean; frames: number; el: React.ReactNode };

const SEGS: Seg[] = [
  { key: "intro", part: 0, dark: true, frames: s(3.6), el: <Intro /> },
  { key: "shopBad", part: 0, dark: false, frames: SHOP_SCENE_FRAMES, el: <ShopStory guarded={false} /> },
  { key: "smsBad", part: 0, dark: true, frames: s(4.6), el: <SmsBad /> },
  { key: "ch1", part: 0, dark: true, frames: s(2.6), el: <ChapterCard n={1} title="პრობლემა" sub="რა პრობლემას წყვეტს Agent Guard" /> },
  { key: "problem", part: 1, dark: true, frames: s(7.4), el: <Problem /> },
  { key: "context", part: 1, dark: false, frames: s(7.5), el: <Context /> },
  { key: "rewind", part: 0, dark: true, frames: s(2.6), el: <Rewind /> },
  { key: "ch2", part: 0, dark: true, frames: s(2.6), el: <ChapterCard n={2} title="დემო" sub="როგორ მუშაობს: მოთხოვნა → გადაწყვეტილება → გადახდა sandbox-ში → სტატუსი" /> },
  { key: "demo", part: 2, dark: !!DEMO_VIDEO, frames: DEMO_FRAMES, el: <Demo /> },
  { key: "ch3", part: 0, dark: true, frames: s(2.6), el: <ChapterCard n={3} title="ტექნოლოგიები" sub="მოდელები, პროტოკოლები და არქიტექტურა" /> },
  { key: "arch", part: 3, dark: false, frames: s(11), el: <Arch /> },
  { key: "proof", part: 3, dark: false, frames: s(4.2), el: <Proof /> },
  { key: "end", part: 0, dark: false, frames: s(4.5), el: <End /> },
];

// სეგმენტის საწყისი კადრი (fade-ები ერთმანეთს T კადრით ფარავს)
const STARTS = SEGS.reduce<number[]>((acc, seg, i) => [...acc, i === 0 ? 0 : acc[i - 1] + SEGS[i - 1].frames - T], []);
export const SUBMISSION_FRAMES = STARTS[STARTS.length - 1] + SEGS[SEGS.length - 1].frames;

const RailLayer: React.FC = () => {
  const f = useCurrentFrame();
  const i = STARTS.reduce((acc, st, k) => (f >= st + T / 2 ? k : acc), 0);
  const seg = SEGS[i];
  if (!seg.part) return null;
  return <Rail part={seg.part} dark={seg.dark} />;
};

export const Submission: React.FC = () => (
  <AbsoluteFill style={{ background: "#08090B" }}>
    <TransitionSeries>
      {SEGS.flatMap((seg, i) => [
        <TransitionSeries.Sequence key={seg.key} durationInFrames={seg.frames} name={seg.key}>{seg.el}</TransitionSeries.Sequence>,
        ...(i < SEGS.length - 1
          ? [<TransitionSeries.Transition key={`${seg.key}-t`} presentation={fade()} timing={linearTiming({ durationInFrames: T })} />]
          : []),
      ])}
    </TransitionSeries>
    <RailLayer />
  </AbsoluteFill>
);
