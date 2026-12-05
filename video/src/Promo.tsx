import React from "react";
import {
  AbsoluteFill, Easing, Img, Sequence, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig,
} from "remotion";
import { C, FONT, s } from "./theme";

// სცენების ხანგრძლივობა წამებში; ჯამი = ვიდეოს სიგრძე
const SCENES = {
  hook: 6.5, single: 3, brand: 4.5, mandate: 7, firewall: 7, decide: 5.5, pay: 7, wall: 5.5, end: 5,
};
export const PROMO_FRAMES = s(Object.values(SCENES).reduce((a, b) => a + b, 0));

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

/** სცენა: ფონი + რბილი შემოსვლა/გასვლა ბუნდოვნებით. */
const Scene: React.FC<{ dark?: boolean; children: React.ReactNode }> = ({ dark, children }) => {
  const frame = useCurrentFrame();
  const { durationInFrames: d } = useVideoConfig();
  const o = interpolate(frame, [0, 8, d - 8, d], [0, 1, 1, 0], clamp);
  return (
    <AbsoluteFill style={{ fontFamily: FONT, color: dark ? "#fff" : C.ink, opacity: o }}>
      {dark ? <DarkBg /> : <LightBg />}
      <AbsoluteFill style={{ filter: `blur(${(1 - o) * 10}px)` }}>{children}</AbsoluteFill>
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

/** „ბიუჯეტი 250₾“ → „აგენტმა გადაიხადა 589₾“ (გადახაზვით). */
const Hook: React.FC = () => {
  const frame = useCurrentFrame();
  const second = frame >= s(2.6);
  const p589 = useP(s(3.4), 18);
  return (
    <Scene dark>
      <AbsoluteFill style={{ alignItems: "center", justifyContent: "center" }}>
        <div style={{ position: "relative", textAlign: "left" }}>
          <div style={{ height: 56, fontSize: 44, fontWeight: 500, color: "#D5D8DD" }}>
            {!second ? <Blur at={6}>ბიუჯეტი</Blur> : <Blur at={s(2.6)}>აგენტმა გადაიხადა</Blur>}
          </div>
          <div style={{ display: "flex", alignItems: "baseline", gap: 40 }}>
            <Blur at={12} style={{ fontSize: 300, fontWeight: 800, letterSpacing: "-0.05em", lineHeight: 1 }}>
              {second ? <Strike at={s(2.9)}>250₾</Strike> : "250₾"}
            </Blur>
            {second && (
              <span style={{ fontSize: 300, fontWeight: 800, letterSpacing: "-0.05em", lineHeight: 1, color: "#fff",
                opacity: p589, filter: `blur(${(1 - p589) * 16}px)`, transform: `translateX(${(1 - p589) * 40}px)` }}>
                589₾
              </span>
            )}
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

const ORDER: [keyof typeof SCENES, React.FC][] = [
  ["hook", Hook], ["single", Single], ["brand", Brand], ["mandate", Mandate], ["firewall", Firewall],
  ["decide", Decide], ["pay", Pay], ["wall", Wall], ["end", End],
];

export const Promo: React.FC = () => {
  let from = 0;
  return (
    <AbsoluteFill style={{ background: "#08090B" }}>
      {ORDER.map(([key, Comp]) => {
        const dur = s(SCENES[key]);
        const seq = <Sequence key={key} from={from} durationInFrames={dur} name={key}><Comp /></Sequence>;
        from += dur;
        return seq;
      })}
    </AbsoluteFill>
  );
};
