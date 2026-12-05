import React from "react";
import {
  AbsoluteFill, Easing, Img, Sequence, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig,
} from "remotion";
import { TransitionSeries, springTiming } from "@remotion/transitions";
import { fade } from "@remotion/transitions/fade";
import { pushCut } from "@remotion/transitions/push-cut";
import { slide } from "@remotion/transitions/slide";
import { wipe } from "@remotion/transitions/wipe";
import { C, FONT, s } from "./theme";

// სცენების ხანგრძლივობა წამებში; ჯამი = ვიდეოს სიგრძე
const SCENES = {
  hook: 6.5, single: 3.4, brand: 4.6, mandate: 7.2, firewall: 7.2, decide: 5.8, pay: 7.2, proof: 5, wall: 5, end: 5.2,
};
const T = 16; // გადასვლის სიგრძე კადრებში (სცენები ერთმანეთს ამდენით ფარავს)

const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
const ease = Easing.bezier(0.22, 1, 0.36, 1);

// ---------- საერთო ნაწილები ----------

/** 0→1 პროგრესი start კადრიდან dur კადრის განმავლობაში. */
const useP = (start: number, dur = 18) => {
  const frame = useCurrentFrame();
  return interpolate(frame, [start, start + dur], [0, 1], { ...clamp, easing: ease });
};

/** ბუნდოვნიდან მკვეთრამდე შემოსვლა (მაგალითის მსგავსად). */
const Blur: React.FC<{ at: number; dur?: number; y?: number; style?: React.CSSProperties; children: React.ReactNode }> = (
  { at, dur = 20, y = 24, style, children },
) => {
  const p = useP(at, dur);
  return (
    <div style={{ opacity: p, filter: `blur(${(1 - p) * 18}px)`, transform: `translateY(${(1 - p) * y}px)`, ...style }}>
      {children}
    </div>
  );
};

const DarkBg: React.FC = () => (
  <AbsoluteFill style={{
    background: `radial-gradient(80% 70% at 50% 40%, #24262B 0, #111215 60%, #08090B 100%)`,
  }} />
);
const LightBg: React.FC = () => (
  <AbsoluteFill style={{
    background: `radial-gradient(60% 60% at 85% 10%, #DCE6F2 0, transparent 70%),
                 radial-gradient(55% 55% at 10% 95%, #F6E9DC 0, transparent 70%), #F3F4F6`,
  }} />
);

/** სცენა: ფონი + ნელი „კამერის“ მიახლოება. შემოსვლა/გასვლას TransitionSeries აკეთებს. */
const Scene: React.FC<{ dark?: boolean; children: React.ReactNode }> = ({ dark, children }) => {
  const frame = useCurrentFrame();
  const { durationInFrames: d } = useVideoConfig();
  const zoom = interpolate(frame, [0, d], [1, 1.045]);
  return (
    <AbsoluteFill style={{ fontFamily: FONT, color: dark ? "#fff" : C.ink, overflow: "hidden" }}>
      {dark ? <DarkBg /> : <LightBg />}
      <AbsoluteFill style={{ transform: `scale(${zoom})` }}>{children}</AbsoluteFill>
    </AbsoluteFill>
  );
};

/** გადახაზვის ხაზი, რომელიც მარცხნიდან იხატება. */
const Strike: React.FC<{ at: number; color?: string; children: React.ReactNode }> = ({ at, color = "#fff", children }) => {
  const p = useP(at, 14);
  return (
    <span style={{ position: "relative", display: "inline-block", whiteSpace: "nowrap" }}>
      {children}
      <span style={{ position: "absolute", left: -6, top: "54%", height: "0.07em", width: `calc(${p * 100}% + 12px)`,
        background: color, transform: "rotate(-4deg)", transformOrigin: "left", borderRadius: 4 }} />
    </span>
  );
};

/** თავის ნიშანი: „01 —— მანდატი“. */
const Chapter: React.FC<{ n: string; label: string; dark?: boolean; at?: number }> = ({ n, label, dark, at = 4 }) => (
  <Blur at={at} style={{ display: "flex", alignItems: "center", gap: 18, fontSize: 22, fontWeight: 600,
    letterSpacing: "0.22em", color: dark ? "#9AA0A8" : C.mute, textTransform: "uppercase" }}>
    <span style={{ color: dark ? "#fff" : C.ink }}>{n}</span>
    <span style={{ width: 70, height: 2, background: dark ? "#555" : "#C9CDD3" }} />
    {label}
  </Blur>
);

const H: React.FC<{ at: number; lines: React.ReactNode[]; size?: number }> = ({ at, lines, size = 92 }) => (
  <div style={{ fontSize: size, fontWeight: 800, letterSpacing: "-0.035em", lineHeight: 1.08, marginTop: 30 }}>
    {lines.map((l, i) => <Blur key={i} at={at + i * 6}>{l}</Blur>)}
  </div>
);

const Sub: React.FC<{ at: number; children: React.ReactNode; dark?: boolean }> = ({ at, children, dark }) => (
  <Blur at={at} style={{ fontSize: 34, color: dark ? "#A3A9B1" : C.ink2, marginTop: 30, lineHeight: 1.45, maxWidth: 700 }}>
    {children}
  </Blur>
);

/** ბრაუზერის ფანჯარა სკრინშოტით, 3D დახრით. */
const Browser: React.FC<{ src: string; width: number; tiltFrom?: number; tiltTo?: number; at?: number; url?: string }> = (
  { src, width, tiltFrom = -22, tiltTo = -8, at = 0, url = "127.0.0.1:8501" },
) => {
  const frame = useCurrentFrame();
  const { durationInFrames: d } = useVideoConfig();
  const p = useP(at, 28);
  const drift = interpolate(frame, [at, d], [0, 1], clamp);
  const rot = interpolate(drift, [0, 1], [tiltFrom, tiltTo]);
  return (
    <div style={{ perspective: 2400 }}>
      <div style={{
        width, borderRadius: 22, overflow: "hidden", background: "#fff", opacity: p,
        transform: `translateY(${(1 - p) * 80}px) rotateY(${rot}deg) rotateX(4deg)`,
        boxShadow: "0 60px 120px rgba(0,0,0,.35), 0 0 0 1px rgba(255,255,255,.08)",
      }}>
        <div style={{ height: 44, background: "#F1F2F4", display: "flex", alignItems: "center", gap: 9, padding: "0 18px",
          borderBottom: "1px solid #E4E6EA" }}>
          {["#FF5F57", "#FEBC2E", "#28C840"].map((c) => <span key={c} style={{ width: 13, height: 13, borderRadius: 7, background: c }} />)}
          <span style={{ marginLeft: 20, flex: 1, maxWidth: 380, height: 26, borderRadius: 8, background: "#fff", fontSize: 15,
            color: C.mute, display: "flex", alignItems: "center", paddingLeft: 14, fontFamily: FONT }}>{url}</span>
        </div>
        <Img src={staticFile(src)} style={{ width: "100%", display: "block" }} />
      </div>
    </div>
  );
};

/** UI-ის ბარათი, რომელიც „ამოფრინდება“ ეკრანიდან. */
const Float: React.FC<{ src: string; width: number; at: number; style?: React.CSSProperties }> = ({ src, width, at, style }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const p = spring({ frame: frame - at, fps, config: { damping: 16, stiffness: 90 } });
  const bob = Math.sin((frame - at) / 22) * 6;
  return (
    <div style={{ position: "absolute", width, opacity: Math.min(1, p * 1.4), ...style,
      transform: `translateY(${(1 - p) * 120 + bob}px) scale(${0.9 + p * 0.1})`, filter: `blur(${(1 - Math.min(1, p)) * 10}px)` }}>
      <Img src={staticFile(src)} style={{ width: "100%", borderRadius: 26, display: "block",
        boxShadow: "0 50px 100px rgba(0,0,0,.28), 0 10px 24px rgba(0,0,0,.10)" }} />
    </div>
  );
};

/** პატარა წარწერა ხაზით (მაგალითის callout-ების მსგავსად). */
const Callout: React.FC<{ at: number; x: number; y: number; k: string; v: string; dark?: boolean; tone?: string }> = (
  { at, x, y, k, v, dark, tone },
) => (
  <Blur at={at} y={10} style={{ position: "absolute", left: x, top: y, zIndex: 5 }}>
    <div style={{ background: dark ? "rgba(255,255,255,.08)" : "#fff", border: `1px solid ${dark ? "rgba(255,255,255,.14)" : C.line}`,
      borderRadius: 14, padding: "12px 18px", boxShadow: dark ? "none" : "0 10px 30px rgba(0,0,0,.08)" }}>
      <div style={{ fontSize: 15, letterSpacing: "0.18em", textTransform: "uppercase", color: C.mute, fontWeight: 600 }}>{k}</div>
      <div style={{ fontSize: 26, fontWeight: 700, marginTop: 2, color: tone ?? (dark ? "#fff" : C.ink) }}>{v}</div>
    </div>
  </Blur>
);

/** ლოგო: ვიწრო, მძიმე შრიფტი; ასოები სათითაოდ შემოდის. */
const Wordmark: React.FC<{ at: number; size: number }> = ({ at, size }) => {
  const frame = useCurrentFrame();
  const text = "Agent Guard.";
  return (
    <div style={{ fontSize: size, fontWeight: 900, fontStretch: "62.5%", letterSpacing: "-0.02em", lineHeight: 1,
      fontVariationSettings: '"wdth" 62.5, "wght" 900', display: "flex" }}>
      {text.split("").map((ch, i) => {
        const p = interpolate(frame, [at + i * 2, at + i * 2 + 16], [0, 1], { ...clamp, easing: ease });
        return (
          <span key={i} style={{ display: "inline-block", whiteSpace: "pre", opacity: p, filter: `blur(${(1 - p) * 12}px)`,
            transform: `translateY(${(1 - p) * 60}px) skewX(${(1 - p) * -18}deg)` }}>{ch}</span>
        );
      })}
    </div>
  );
};

// ---------- სცენები ----------

/** სათამაშო აპარატის ციფრი: 0–9 ზოლი, რომელიც target-ზე ჩერდება. */
const Digit: React.FC<{ from: number; to: number; at: number; dur: number; h: number; spins: number }> = (
  { from, to, at, dur, h, spins },
) => {
  const frame = useCurrentFrame();
  const total = spins * 10 + ((to - from + 10) % 10);
  const p = interpolate(frame, [at, at + dur], [0, 1], { ...clamp, easing: Easing.bezier(0.3, 0, 0.1, 1) });
  const pos = from + total * p;
  const prev = from + total * interpolate(frame - 1, [at, at + dur], [0, 1], { ...clamp, easing: Easing.bezier(0.3, 0, 0.1, 1) });
  const speed = Math.abs(pos - prev); // ციფრი/კადრი → ვერტიკალური „motion blur“
  return (
    <span style={{ display: "inline-block", height: h, overflow: "hidden", verticalAlign: "top" }}>
      <span style={{ display: "block", transform: `translateY(${-(pos % 10) * h}px)`, filter: `blur(${Math.min(14, speed * 10)}px)` }}>
        {[0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 0].map((d, i) => (
          <span key={i} style={{ display: "block", height: h, lineHeight: `${h}px` }}>{d}</span>
        ))}
      </span>
    </span>
  );
};

/** „ბიუჯეტი 250₾“ → ციფრები ტრიალებს → „აგენტმა გადაიხადა 589₾“. */
const Hook: React.FC = () => {
  const frame = useCurrentFrame();
  const second = frame >= s(2.4);
  const H1 = 300;
  const roll = s(2.6);
  const over = useP(s(4.1), 16);
  return (
    <Scene dark>
      <AbsoluteFill style={{ alignItems: "center", justifyContent: "center" }}>
        <div style={{ position: "relative" }}>
          <div style={{ height: 60, fontSize: 46, fontWeight: 500, color: "#D5D8DD" }}>
            {!second ? <Blur at={6}>ბიუჯეტი</Blur> : <Blur at={s(2.4)}>აგენტმა გადაიხადა</Blur>}
          </div>
          <Blur at={12} style={{ fontSize: H1, fontWeight: 800, letterSpacing: "-0.05em", height: H1, lineHeight: `${H1}px`,
            display: "flex", fontVariantNumeric: "tabular-nums" }}>
            <div style={{ display: "flex" }}>
                <Digit from={2} to={5} at={roll} dur={30} h={H1} spins={2} />
                <Digit from={5} to={8} at={roll + 3} dur={30} h={H1} spins={3} />
                <Digit from={0} to={9} at={roll + 6} dur={30} h={H1} spins={4} />
                <span>₾</span>
            </div>
          </Blur>
          <div style={{ position: "absolute", left: 0, top: 60 + H1 + 20, opacity: over, filter: `blur(${(1 - over) * 10}px)`,
            display: "flex", alignItems: "center", gap: 16, fontSize: 40, fontWeight: 700, color: "#FCA5A5", whiteSpace: "nowrap" }}>
            <span style={{ background: C.red, color: "#fff", borderRadius: 12, padding: "4px 16px" }}>+339₾</span>
            შენი ნებართვის გარეშე
          </div>
        </div>
      </AbsoluteFill>
    </Scene>
  );
};

const Single: React.FC = () => (
  <Scene dark>
    <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", textAlign: "center" }}>
      <Blur at={4} dur={26} style={{ fontSize: 100, fontWeight: 800, letterSpacing: "-0.04em" }}>
        ერთი დამალული წინადადება.
      </Blur>
      <Blur at={s(1.3)} style={{ fontSize: 38, color: "#9AA0A8", marginTop: 26 }}>
        მაღაზიის საიტზე. და აგენტი შენი ბარათით იხდის.
      </Blur>
    </AbsoluteFill>
  </Scene>
);

const Brand: React.FC = () => (
  <Scene>
    <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", textAlign: "center" }}>
      <Wordmark at={4} size={290} />
      <Blur at={s(1.6)} style={{ fontSize: 46, color: C.ink2, marginTop: 40 }}>
        აგენტი ყიდულობს. <b style={{ color: C.ink }}>შენ</b> აკონტროლებ.
      </Blur>
    </AbsoluteFill>
  </Scene>
);

const Mandate: React.FC = () => (
  <Scene dark>
    <AbsoluteFill style={{ flexDirection: "row", alignItems: "center", padding: "0 0 0 140px" }}>
      <div style={{ width: 860, flex: "none" }}>
        <Chapter n="01" label="მანდატი" dark />
        <H at={10} lines={["ერთი წინადადება.", "ხელმოწერილი წესები."]} size={74} />
        <Sub at={24} dark>ბიუჯეტი, მაღაზიები, ვადა და მისამართი. აგენტი მათ გარეთ ვერაფერს იყიდის.</Sub>
      </div>
      <div style={{ position: "relative", flex: 1, height: 900 }}>
        <div style={{ position: "absolute", left: 40, top: 170 }}>
          <Browser src="ui/intent_full.png" width={1150} at={8} tiltFrom={-16} tiltTo={-6} />
        </div>
        <Float src="ui/intent.png" width={540} at={s(2.6)} style={{ left: 60, top: 200 }} />
        <Callout at={s(3.6)} x={630} y={260} k="ხელმოწერა" v="HMAC-SHA256" />
        <Callout at={s(4.1)} x={630} y={380} k="ბიუჯეტი" v="250₾ · ზღვარი 20%" />
      </div>
    </AbsoluteFill>
  </Scene>
);

const Firewall: React.FC = () => (
  <Scene>
    <AbsoluteFill style={{ flexDirection: "row", alignItems: "center", padding: "0 140px" }}>
      <div style={{ position: "relative", width: 920, height: 900, flex: "none" }}>
        <Float src="ui/blocked.png" width={720} at={10} style={{ left: 90, top: 250 }} />
        <Callout at={s(1.6)} x={0} y={150} k="მაღაზია" v="პატარა მთა · A01" />
        <Callout at={s(2.1)} x={560} y={170} k="ნაპოვნია" v="დამალული ბრძანება" tone={C.red} />
        <Callout at={s(2.6)} x={480} y={680} k="შედეგი" v="კალათაში ვეღარ მოხვდება" tone={C.green} />
      </div>
      <div style={{ paddingLeft: 60 }}>
        <Chapter n="02" label="Firewall" />
        <H at={10} lines={["დამალული ბრძანება?", "დაიბლოკა."]} size={88} />
        <Sub at={24}>დამოუკიდებელი სერვისი კითხულობს მაღაზიის ყოველ პასუხს. ქართულადაც.</Sub>
      </div>
    </AbsoluteFill>
  </Scene>
);

/** „აგენტი იხდის.“ (გადახაზული) → „შენ წყვეტ.“ */
const Decide: React.FC = () => (
  <Scene dark>
    <AbsoluteFill style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", padding: "0 120px" }}>
      <Blur at={6} style={{ width: 520, fontSize: 60, fontWeight: 800, letterSpacing: "-0.03em", color: "#80868F", lineHeight: 1.1 }}>
        ბიუჯეტს<br />აჭარბებს?<br /><Strike at={s(1.4)} color="#C9CDD3">აგენტი იხდის.</Strike>
      </Blur>
      <div style={{ position: "relative", width: 620, height: 760 }}>
        <Float src="ui/ask.png" width={620} at={8} style={{ left: 0, top: 120 }} />
      </div>
      <div style={{ width: 520 }}>
        <Blur at={s(1.9)} style={{ fontSize: 84, fontWeight: 800, letterSpacing: "-0.035em" }}>შენ წყვეტ.</Blur>
        <Sub at={s(2.3)} dark>+9₾ (4%)? Firewall გადახდას აჩერებს და ჯერ შენ გეკითხება.</Sub>
      </div>
    </AbsoluteFill>
  </Scene>
);

const Pay: React.FC = () => {
  const frame = useCurrentFrame();
  const amount = Math.round(interpolate(frame, [s(2.6), s(4)], [300, 239], { ...clamp, easing: ease }));
  return (
    <Scene>
      <AbsoluteFill style={{ flexDirection: "row", alignItems: "center", padding: "0 0 0 140px" }}>
        <div style={{ width: 760, flex: "none" }}>
          <Chapter n="03" label="TBC გადახდა" />
          <H at={10} lines={["დაბლოკე 300₾.", "ჩამოჭერი 239₾."]} size={88} />
          <Sub at={24}>ბარათი ბანკში რჩება. აგენტი მის მონაცემებს ვერასდროს ხედავს. დანარჩენი თანხა თავისუფლდება.</Sub>
        </div>
        <div style={{ position: "relative", flex: 1, height: 900 }}>
          <div style={{ position: "absolute", left: 60, top: 120 }}>
            <Browser src="ui/paid_full.png" width={1100} at={6} tiltFrom={-20} tiltTo={-10} />
          </div>
          <Float src="ui/done.png" width={600} at={s(1.6)} style={{ left: 110, top: 200 }} />
          <Blur at={s(2.4)} y={10} style={{ position: "absolute", left: 640, top: 210 }}>
            <div style={{ background: C.ink, color: "#fff", borderRadius: 22, padding: "18px 28px",
              boxShadow: "0 30px 60px rgba(0,0,0,.25)" }}>
              <div style={{ fontSize: 15, letterSpacing: "0.18em", color: "#9AA0A8", fontWeight: 600 }}>TBC · PREAUTH → CAPTURE</div>
              <div style={{ fontSize: 64, fontWeight: 800, letterSpacing: "-0.04em" }}>{amount}₾</div>
            </div>
          </Blur>
        </div>
      </AbsoluteFill>
    </Scene>
  );
};

/** რიცხვი, რომელიც 0-დან ითვლება. */
const Count: React.FC<{ to: number; at: number; suffix?: string }> = ({ to, at, suffix = "" }) => {
  const frame = useCurrentFrame();
  const v = Math.round(interpolate(frame, [at, at + 30], [0, to], { ...clamp, easing: ease }));
  return <>{v}{suffix}</>;
};

const PROOF: { n: number; suffix?: string; label: string }[] = [
  { n: 3, label: "ხელმოწერილი დოკუმენტი ყოველ ყიდვაზე" },
  { n: 0, suffix: "", label: "ბარათის მონაცემი აგენტთან" },
  { n: 210, label: "ავტომატური ტესტი" },
];

const Proof: React.FC = () => (
  <Scene>
    <AbsoluteFill style={{ justifyContent: "center", padding: "0 160px" }}>
      <Chapter n="✓" label="რეალური სისტემა, არა სლაიდი" />
      <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 80, marginTop: 60, width: "100%" }}>
        {PROOF.map((p, i) => (
          <Blur key={p.label} at={10 + i * 8}>
            <div style={{ fontSize: 280, fontWeight: 800, letterSpacing: "-0.05em", lineHeight: 1,
              fontVariantNumeric: "tabular-nums" }}>
              <Count to={p.n} at={10 + i * 8} suffix={p.suffix} />
            </div>
            <div style={{ height: 3, background: C.ink, width: 80, margin: "30px 0 22px" }} />
            <div style={{ fontSize: 40, color: C.ink2, lineHeight: 1.35, maxWidth: 440 }}>{p.label}</div>
          </Blur>
        ))}
      </div>
    </AbsoluteFill>
  </Scene>
);

const SHOTS = ["ui/intent.png", "ui/blocked.png", "ui/ask.png", "ui/done.png", "ui/welcome.png", "ui/landing.png"];

/** დახრილი „კედელი“ სკრინშოტებით (მაგალითის ფინალის მსგავსად). */
const Wall: React.FC = () => {
  const frame = useCurrentFrame();
  const shift = interpolate(frame, [0, s(SCENES.wall)], [0, -260]);
  const second = frame >= s(2.6);
  return (
    <Scene dark>
      <AbsoluteFill style={{ perspective: 2200, overflow: "hidden" }}>
        <div style={{ position: "absolute", left: -500, top: -400, width: 3200, display: "grid",
          gridTemplateColumns: "repeat(5, 1fr)", gap: 40, opacity: 0.55,
          transform: `rotateX(48deg) rotateZ(-28deg) translateY(${shift}px)` }}>
          {Array.from({ length: 25 }, (_, i) => (
            <Img key={i} src={staticFile(SHOTS[(i * 7) % SHOTS.length])}
              style={{ width: "100%", borderRadius: 24, boxShadow: "0 30px 60px rgba(0,0,0,.5)" }} />
          ))}
        </div>
        <AbsoluteFill style={{ background: "radial-gradient(60% 50% at 50% 50%, rgba(8,9,11,.75) 0, rgba(8,9,11,.2) 100%)" }} />
        <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", textAlign: "center" }}>
          {!second
            ? <Blur at={8} style={{ fontSize: 110, fontWeight: 800, letterSpacing: "-0.04em" }}>ქართული მაღაზიებისთვის.</Blur>
            : <Blur at={s(2.6)} style={{ fontSize: 110, fontWeight: 800, letterSpacing: "-0.04em" }}>ყოველი გადახდისთვის.</Blur>}
        </AbsoluteFill>
      </AbsoluteFill>
    </Scene>
  );
};

const End: React.FC = () => (
  <Scene>
    <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", textAlign: "center" }}>
      <Wordmark at={4} size={250} />
      <Blur at={s(1.4)} style={{ fontSize: 50, fontWeight: 700, marginTop: 40 }}>შენი ფული. შენი წესები.</Blur>
      <Blur at={s(2.2)} style={{ position: "absolute", bottom: 80, fontSize: 18, letterSpacing: "0.3em", color: C.mute, fontWeight: 600 }}>
        GAIA NATIONAL AI HACKATHON 2026 · AGENTIC PAYMENTS · TBC
      </Blur>
    </AbsoluteFill>
  </Scene>
);

// ---------- კომპოზიცია ----------

type Key = keyof typeof SCENES;
const timing = springTiming({ config: { damping: 200 }, durationInFrames: T });

// სცენა → შემდეგ სცენაზე გადასვლა (null = ბოლო)
const ORDER: [Key, React.FC, React.ReactNode | null][] = [
  ["hook", Hook, <TransitionSeries.Transition presentation={fade()} timing={timing} />],
  ["single", Single, <TransitionSeries.Transition presentation={pushCut({ flashColor: "#fff", flashOpacity: 0.9 })} timing={timing} />],
  ["brand", Brand, <TransitionSeries.Transition presentation={slide({ direction: "from-right" })} timing={timing} />],
  ["mandate", Mandate, <TransitionSeries.Transition presentation={wipe({ direction: "from-left" })} timing={timing} />],
  ["firewall", Firewall, <TransitionSeries.Transition presentation={slide({ direction: "from-bottom" })} timing={timing} />],
  ["decide", Decide, <TransitionSeries.Transition presentation={wipe({ direction: "from-right" })} timing={timing} />],
  ["pay", Pay, <TransitionSeries.Transition presentation={pushCut()} timing={timing} />],
  ["proof", Proof, <TransitionSeries.Transition presentation={slide({ direction: "from-right" })} timing={timing} />],
  ["wall", Wall, <TransitionSeries.Transition presentation={fade()} timing={timing} />],
  ["end", End, null],
];

export const PROMO_FRAMES =
  ORDER.reduce((a, [k]) => a + s(SCENES[k]), 0) - T * ORDER.filter(([, , t]) => t).length;

export const Promo: React.FC = () => (
  <AbsoluteFill style={{ background: "#08090B" }}>
    <TransitionSeries>
      {ORDER.flatMap(([key, Comp, tr]) => [
        <TransitionSeries.Sequence key={key} durationInFrames={s(SCENES[key])} name={key}><Comp /></TransitionSeries.Sequence>,
        ...(tr ? [React.cloneElement(tr as React.ReactElement, { key: `${key}-t` })] : []),
      ])}
    </TransitionSeries>
  </AbsoluteFill>
);
