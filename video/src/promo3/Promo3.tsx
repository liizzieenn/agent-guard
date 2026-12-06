// მშვიდი პრომო (v2-ის სტილით), ახალი სკრიპტის ინფორმაციით: კალამი 3₾ + მიტანა 5₾ = 8₾, ლიმიტი 3₾,
// შენი დასტური, Devnet გადახდა, მტკიცებულება, რეფანდის მოთხოვნა, ყოველდღიური მაგალითები. ხმის გარეშე.
import React from "react";
import {
  AbsoluteFill, Easing, Img, OffthreadVideo, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig,
} from "remotion";
import { TransitionSeries, springTiming } from "@remotion/transitions";
import { fade } from "@remotion/transitions/fade";
import { slide } from "@remotion/transitions/slide";
import { C, FONT, s } from "../theme";

const SCENES = {
  hook: 6.6, single: 3.6, brand: 4.6, everyday: 7.6, order: 7.2, stop: 7.4, confirm: 6.2, pay: 6.6, proof: 5.6,
  refund: 6.4, wall: 5, end: 5.6,
};
const T = 20; // გადასვლა: რბილი და ნელი

const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
const ease = Easing.bezier(0.22, 1, 0.36, 1);
const GOLD = "#B45309";

// ---------- საერთო ----------

const useP = (start: number, dur = 18) => {
  const frame = useCurrentFrame();
  return interpolate(frame, [start, start + dur], [0, 1], { ...clamp, easing: ease });
};

const Blur: React.FC<{ at: number; dur?: number; y?: number; style?: React.CSSProperties; children: React.ReactNode }> = (
  { at, dur = 22, y = 24, style, children },
) => {
  const p = useP(at, dur);
  return <div style={{ opacity: p, filter: `blur(${(1 - p) * 18}px)`, transform: `translateY(${(1 - p) * y}px)`, ...style }}>{children}</div>;
};

const DarkBg: React.FC = () => (
  <AbsoluteFill style={{ background: "radial-gradient(80% 70% at 50% 40%, #24262B 0, #111215 60%, #08090B 100%)" }} />
);
const LightBg: React.FC = () => (
  <AbsoluteFill style={{ background: `radial-gradient(60% 60% at 85% 10%, #DCE6F2 0, transparent 70%),
    radial-gradient(55% 55% at 10% 95%, #F6E9DC 0, transparent 70%), #F3F4F6` }} />
);

const Scene: React.FC<{ dark?: boolean; children: React.ReactNode }> = ({ dark, children }) => {
  const frame = useCurrentFrame();
  const { durationInFrames: d } = useVideoConfig();
  return (
    <AbsoluteFill style={{ fontFamily: FONT, color: dark ? "#fff" : C.ink, overflow: "hidden" }}>
      {dark ? <DarkBg /> : <LightBg />}
      <AbsoluteFill style={{ transform: `scale(${interpolate(frame, [0, d], [1, 1.04])})` }}>{children}</AbsoluteFill>
    </AbsoluteFill>
  );
};

const Strike: React.FC<{ at: number; color?: string; children: React.ReactNode }> = ({ at, color = "#fff", children }) => {
  const p = useP(at, 16);
  return (
    <span style={{ position: "relative", display: "inline-block", whiteSpace: "nowrap" }}>
      {children}
      <span style={{ position: "absolute", left: -6, top: "54%", height: "0.07em", width: `calc(${p * 100}% + 12px)`,
        background: color, transform: "rotate(-4deg)", transformOrigin: "left", borderRadius: 4 }} />
    </span>
  );
};

const Chapter: React.FC<{ n: string; label: string; dark?: boolean; at?: number }> = ({ n, label, dark, at = 4 }) => (
  <Blur at={at} style={{ display: "flex", alignItems: "center", gap: 18, fontSize: 22, fontWeight: 600,
    letterSpacing: "0.22em", color: dark ? "#9AA0A8" : C.mute, textTransform: "uppercase" }}>
    <span style={{ color: dark ? "#fff" : C.ink }}>{n}</span>
    <span style={{ width: 70, height: 2, background: dark ? "#555" : "#C9CDD3" }} />
    {label}
  </Blur>
);

const H: React.FC<{ at: number; lines: React.ReactNode[]; size?: number }> = ({ at, lines, size = 88 }) => (
  <div style={{ fontSize: size, fontWeight: 800, letterSpacing: "-0.035em", lineHeight: 1.08, marginTop: 30 }}>
    {lines.map((l, i) => <Blur key={i} at={at + i * 7}>{l}</Blur>)}
  </div>
);

const Sub: React.FC<{ at: number; children: React.ReactNode; dark?: boolean }> = ({ at, children, dark }) => (
  <Blur at={at} style={{ fontSize: 34, color: dark ? "#A3A9B1" : C.ink2, marginTop: 30, lineHeight: 1.45, maxWidth: 700 }}>{children}</Blur>
);

/** ბრაუზერის ფანჯარა ნამდვილი ჩანაწერით, ნელი 3D დახრით */
const BrowserClip: React.FC<{ src: string; at?: number; trim?: number; width: number; url: string; tiltFrom?: number; tiltTo?: number }> = (
  { src, at = 0, trim = 0, width, url, tiltFrom = -18, tiltTo = -7 },
) => {
  const frame = useCurrentFrame();
  const { durationInFrames: d } = useVideoConfig();
  const p = useP(at, 30);
  const rot = interpolate(frame, [at, d], [tiltFrom, tiltTo], clamp);
  return (
    <div style={{ perspective: 2400 }}>
      <div style={{ width, borderRadius: 22, overflow: "hidden", background: "#fff", opacity: p,
        transform: `translateY(${(1 - p) * 80}px) rotateY(${rot}deg) rotateX(4deg)`,
        boxShadow: "0 60px 120px rgba(0,0,0,.35), 0 0 0 1px rgba(255,255,255,.08)" }}>
        <div style={{ height: 44, background: "#F1F2F4", display: "flex", alignItems: "center", gap: 9, padding: "0 18px",
          borderBottom: "1px solid #E4E6EA" }}>
          {["#FF5F57", "#FEBC2E", "#28C840"].map((c) => <span key={c} style={{ width: 13, height: 13, borderRadius: 7, background: c }} />)}
          <span style={{ marginLeft: 20, flex: 1, maxWidth: 380, height: 26, borderRadius: 8, background: "#fff", fontSize: 15,
            color: C.mute, display: "flex", alignItems: "center", paddingLeft: 14, fontFamily: FONT }}>{url}</span>
        </div>
        <div style={{ aspectRatio: "16 / 9", background: "#fff" }}>
          <OffthreadVideo src={staticFile(src)} trimBefore={Math.round(trim * 30)} muted style={{ width: "100%", height: "100%", objectFit: "cover" }} />
        </div>
      </div>
    </div>
  );
};

/** UI ბარათი (ხატავს აპის ბარათს ახალი მონაცემებით) */
const Card: React.FC<{ at: number; width: number; style?: React.CSSProperties; children: React.ReactNode }> = ({ at, width, style, children }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const p = spring({ frame: frame - at, fps, config: { damping: 18, stiffness: 80 } });
  const bob = Math.sin((frame - at) / 24) * 5;
  return (
    <div style={{ position: "absolute", width, opacity: Math.min(1, p * 1.4), ...style,
      transform: `translateY(${(1 - p) * 110 + bob}px) scale(${0.92 + p * 0.08})`, filter: `blur(${(1 - Math.min(1, p)) * 10}px)` }}>
      <div style={{ background: "#fff", color: C.ink, borderRadius: 26, padding: "30px 34px", fontFamily: FONT,
        boxShadow: "0 50px 100px rgba(0,0,0,.28), 0 10px 24px rgba(0,0,0,.10)" }}>{children}</div>
    </div>
  );
};

const CardHead: React.FC<{ icon: string; title: string; tone?: string }> = ({ icon, title, tone = C.ink }) => (
  <div style={{ display: "flex", alignItems: "center", gap: 14, fontSize: 30, fontWeight: 800, color: tone }}>
    <span style={{ fontSize: 34 }}>{icon}</span>{title}
  </div>
);

const Row: React.FC<{ k: string; v: React.ReactNode; bold?: boolean; tone?: string }> = ({ k, v, bold, tone }) => (
  <div style={{ display: "flex", justifyContent: "space-between", fontSize: 28, padding: "12px 0", borderTop: `1px solid ${C.line}`,
    fontWeight: bold ? 800 : 500, color: tone ?? C.ink }}>
    <span style={{ color: bold ? undefined : C.ink2 }}>{k}</span><span>{v}</span>
  </div>
);

const Btn: React.FC<{ children: React.ReactNode; ghost?: boolean }> = ({ children, ghost }) => (
  <span style={{ display: "inline-block", padding: "14px 26px", borderRadius: 14, fontSize: 26, fontWeight: 700,
    background: ghost ? "transparent" : C.ink, color: ghost ? C.ink : "#fff", border: `2px solid ${C.ink}` }}>{children}</span>
);

const Wordmark: React.FC<{ at: number; size: number }> = ({ at, size }) => {
  const frame = useCurrentFrame();
  return (
    <div style={{ fontSize: size, fontWeight: 900, letterSpacing: "-0.02em", lineHeight: 1,
      fontVariationSettings: '"wdth" 62.5, "wght" 900', display: "flex" }}>
      {"Agent Guard.".split("").map((ch, i) => {
        const p = interpolate(frame, [at + i * 2, at + i * 2 + 18], [0, 1], { ...clamp, easing: ease });
        return (
          <span key={i} style={{ display: "inline-block", whiteSpace: "pre", opacity: p, filter: `blur(${(1 - p) * 12}px)`,
            transform: `translateY(${(1 - p) * 60}px) skewX(${(1 - p) * -18}deg)` }}>{ch}</span>
        );
      })}
    </div>
  );
};

/** სათამაშო აპარატის ციფრი */
const Digit: React.FC<{ from: number; to: number; at: number; dur: number; h: number; spins: number }> = ({ from, to, at, dur, h, spins }) => {
  const frame = useCurrentFrame();
  const total = spins * 10 + ((to - from + 10) % 10);
  const curve = Easing.bezier(0.3, 0, 0.1, 1);
  const pos = from + total * interpolate(frame, [at, at + dur], [0, 1], { ...clamp, easing: curve });
  const prev = from + total * interpolate(frame - 1, [at, at + dur], [0, 1], { ...clamp, easing: curve });
  return (
    <span style={{ display: "inline-block", height: h, overflow: "hidden", verticalAlign: "top" }}>
      <span style={{ display: "block", transform: `translateY(${-(pos % 10) * h}px)`, filter: `blur(${Math.min(14, Math.abs(pos - prev) * 10)}px)` }}>
        {[0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 0].map((dd, i) => <span key={i} style={{ display: "block", height: h, lineHeight: `${h}px` }}>{dd}</span>)}
      </span>
    </span>
  );
};

// ---------- სცენები ----------

/** „ლიმიტი 3₾“ → ციფრი ტრიალებს → „კალამი + მიტანა 8₾“ → „გადახდა შეჩერდა“ */
const Hook: React.FC = () => {
  const frame = useCurrentFrame();
  const second = frame >= s(2.4);
  const H1 = 300;
  const over = useP(s(4.2), 18);
  return (
    <Scene dark>
      <AbsoluteFill style={{ alignItems: "center", justifyContent: "center" }}>
        <div style={{ position: "relative" }}>
          <div style={{ height: 60, fontSize: 46, fontWeight: 500, color: "#D5D8DD" }}>
            {!second ? <Blur at={6}>ლიმიტი</Blur> : <Blur at={s(2.4)}>კალამი + მიტანა</Blur>}
          </div>
          <Blur at={12} style={{ fontSize: H1, fontWeight: 800, letterSpacing: "-0.05em", height: H1, lineHeight: `${H1}px`,
            display: "flex", fontVariantNumeric: "tabular-nums" }}>
            <Digit from={3} to={8} at={s(2.6)} dur={34} h={H1} spins={2} /><span>₾</span>
          </Blur>
          <div style={{ position: "absolute", left: 0, top: 60 + H1 + 20, opacity: over, filter: `blur(${(1 - over) * 10}px)`,
            display: "flex", alignItems: "center", gap: 16, fontSize: 40, fontWeight: 700, color: "#FCD34D", whiteSpace: "nowrap" }}>
            <span style={{ background: "#F59E0B", color: "#111", borderRadius: 12, padding: "4px 16px" }}>⏸</span>
            გადახდა შეჩერდა
          </div>
        </div>
      </AbsoluteFill>
    </Scene>
  );
};

const Single: React.FC = () => (
  <Scene dark>
    <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", textAlign: "center" }}>
      <Blur at={4} dur={28} style={{ fontSize: 100, fontWeight: 800, letterSpacing: "-0.04em" }}>აგენტი ლიმიტს ვერ ცვლის.</Blur>
      <Blur at={s(1.4)} style={{ fontSize: 40, color: "#9AA0A8", marginTop: 26 }}>ამას მხოლოდ შენ წყვეტ.</Blur>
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

const ASKS = [
  { icon: "👟", t: "შავი ფეხსაცმელი, 42 ზომა, 150₾-მდე" },
  { icon: "☕", t: "კაპუჩინო სამუშაო დღეებში 9:00-ზე, 15₾-მდე", note: "მაგალითი" },
  { icon: "⭐", t: "გამოწერა: 9.99₾/თვე, განახლება ყოველ თვე" },
];

const Everyday: React.FC = () => (
  <Scene dark>
    <AbsoluteFill style={{ flexDirection: "row", alignItems: "center", padding: "0 0 0 140px" }}>
      <div style={{ width: 840, flex: "none" }}>
        <Chapter n="00" label="ყოველდღე" dark />
        <H at={10} lines={["ერთხელ ეუბნები,", "რა გინდა."]} size={84} />
        <div style={{ display: "grid", gap: 18, marginTop: 40 }}>
          {ASKS.map((a, i) => (
            <Blur key={a.t} at={30 + i * 14} style={{ display: "flex", gap: 18, alignItems: "center", fontSize: 32, padding: "16px 22px",
              borderRadius: 18, background: "rgba(255,255,255,.06)", border: "1px solid rgba(255,255,255,.12)" }}>
              <span style={{ fontSize: 34 }}>{a.icon}</span><span style={{ flex: 1 }}>{a.t}</span>
              {a.note ? <span style={{ fontSize: 20, letterSpacing: "0.14em", color: "#9AA0A8", textTransform: "uppercase" }}>{a.note}</span> : null}
            </Blur>
          ))}
        </div>
      </div>
      <div style={{ position: "relative", flex: 1, height: 900 }}>
        <div style={{ position: "absolute", left: 60, top: 90 }}>
          <BrowserClip src="rec/subscription.mp4" trim={1.5} at={8} width={940} url="ყველაფერი · ჩემი ანგარიში" />
        </div>
        <div style={{ position: "absolute", left: 220, top: 470 }}>
          <BrowserClip src="rec/coffee.mp4" trim={2.5} at={s(1.6)} width={760} url="ჩქარა · დილის ფინჯანი" tiltFrom={-12} tiltTo={-4} />
        </div>
      </div>
    </AbsoluteFill>
  </Scene>
);

const Order: React.FC = () => (
  <Scene>
    <AbsoluteFill style={{ flexDirection: "row", alignItems: "center", padding: "0 0 0 140px" }}>
      <div style={{ width: 760, flex: "none" }}>
        <Chapter n="01" label="ჩატიდან შეკვეთამდე" />
        <H at={10} lines={["„მაჩვენე კალამი“"]} size={92} />
        <Sub at={24}>ქართულად წერ, რა გინდა. აგენტი პოულობს ვარიანტს და მხოლოდ საჭირო დეტალებს გთხოვს. შენახულ მისამართს თავიდან აღარ წერ.</Sub>
      </div>
      <div style={{ position: "relative", flex: 1, height: 900 }}>
        <div style={{ position: "absolute", left: 40, top: 150 }}>
          <BrowserClip src="rec/pen.mp4" trim={1} at={6} width={1000} url="ყველაფერი · მაღაზია" />
        </div>
        <Blur at={s(1.8)} y={12} style={{ position: "absolute", left: 470, top: 90 }}>
          <div style={{ background: C.ink, color: "#fff", borderRadius: "26px 26px 6px 26px", padding: "18px 28px", fontSize: 34, fontWeight: 600,
            boxShadow: "0 30px 60px rgba(0,0,0,.25)" }}>მაჩვენე კალამი</div>
        </Blur>
        <Card at={s(3)} width={440} style={{ left: 470, top: 540 }}>
          <CardHead icon="🖊️" title="კალამი · 3₾" />
          <Row k="მისამართი" v="შენახული ✓" />
          <div style={{ marginTop: 16 }}><Btn>არჩევა</Btn></div>
        </Card>
      </div>
    </AbsoluteFill>
  </Scene>
);

const Stop: React.FC = () => (
  <Scene dark>
    <AbsoluteFill style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", padding: "0 120px" }}>
      <Blur at={6} style={{ width: 520, fontSize: 60, fontWeight: 800, letterSpacing: "-0.03em", color: "#80868F", lineHeight: 1.1 }}>
        ჯამი ლიმიტს<br />აჭარბებს?<br /><Strike at={s(1.6)} color="#C9CDD3">აგენტი იხდის.</Strike>
      </Blur>
      <div style={{ position: "relative", width: 600, height: 760 }}>
        <Card at={10} width={600} style={{ left: 0, top: 130 }}>
          <CardHead icon="⏸" title="გადახდა შეჩერდა" tone={GOLD} />
          <div style={{ marginTop: 18 }}>
            <Row k="კალამი" v="3.00₾" />
            <Row k="მიტანა" v="5.00₾" />
            <Row k="ჯამი" v="8.00₾" bold />
            <Row k="მანდატის ლიმიტი" v="3.00₾" tone={GOLD} bold />
          </div>
          <div style={{ fontSize: 24, color: C.ink2, marginTop: 14 }}>გადახდა ბანკში არ გაგზავნილა.</div>
        </Card>
      </div>
      <div style={{ width: 520 }}>
        <Blur at={s(2.2)} style={{ fontSize: 84, fontWeight: 800, letterSpacing: "-0.035em" }}>Firewall აჩერებს.</Blur>
        <Sub at={s(2.6)} dark>დამოუკიდებელი სერვისი. აგენტი ლიმიტს თვითონ ვერ ცვლის.</Sub>
      </div>
    </AbsoluteFill>
  </Scene>
);

const Confirm: React.FC = () => {
  const frame = useCurrentFrame();
  const limit = Math.round(interpolate(frame, [s(2.2), s(3.2)], [3, 8], { ...clamp, easing: ease }));
  return (
    <Scene>
      <AbsoluteFill style={{ flexDirection: "row", alignItems: "center", padding: "0 140px" }}>
        <div style={{ position: "relative", width: 900, height: 900, flex: "none" }}>
          <Card at={10} width={620} style={{ left: 120, top: 230 }}>
            <CardHead icon="✍️" title="ახალი პირობები" />
            <div style={{ marginTop: 18 }}>
              <Row k="ლიმიტი" v={<span style={{ fontVariantNumeric: "tabular-nums" }}>{limit}.00₾</span>} bold />
              <Row k="საბოლოო ჯამი" v="8.00₾" />
            </div>
            <div style={{ display: "flex", gap: 14, marginTop: 20 }}><Btn>კი, გადავიხადო</Btn><Btn ghost>არა</Btn></div>
          </Card>
        </div>
        <div style={{ paddingLeft: 40 }}>
          <Chapter n="02" label="შენი დასტური" />
          <H at={10} lines={["ლიმიტს შენ ცვლი.", "აგენტი — არა."]} size={84} />
          <Sub at={26}>ახალ ჯამს ხედავ და ადასტურებ. მხოლოდ ამის შემდეგ შეიძლება გადახდა.</Sub>
        </div>
      </AbsoluteFill>
    </Scene>
  );
};

const Pay: React.FC = () => (
  <Scene dark>
    <AbsoluteFill style={{ flexDirection: "row", alignItems: "center", padding: "0 0 0 140px" }}>
      <div style={{ width: 800, flex: "none" }}>
        <Chapter n="03" label="Solana Devnet" dark />
        <H at={10} lines={["გადახდილია."]} size={110} />
        <Sub at={24} dark>მაღაზია ჯერ ამოწმებს გადარიცხვას და მხოლოდ შემდეგ ნიშნავს შეკვეთას გადახდილად.</Sub>
      </div>
      <div style={{ position: "relative", flex: 1, height: 900 }}>
        <Card at={8} width={620} style={{ left: 120, top: 250 }}>
          <CardHead icon="✅" title="გადახდილია" tone={C.green} />
          <div style={{ marginTop: 18 }}>
            <Row k="კალამი + მიტანა" v="8.00₾" bold />
            <Row k="ქსელი" v="Solana Devnet" />
            <Row k="მაღაზიამ შეამოწმა" v="✓" tone={C.green} />
            <Row k="შეკვეთა" v="ნომერი მიღებულია" />
          </div>
        </Card>
      </div>
    </AbsoluteFill>
  </Scene>
);

const Proof: React.FC = () => (
  <Scene>
    <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", textAlign: "center" }}>
      <Chapter n="✓" label="მტკიცებულება" at={4} />
      <Blur at={12} style={{ fontSize: 96, fontWeight: 800, letterSpacing: "-0.04em", marginTop: 34 }}>
        არა მხოლოდ მწვანე წარწერა.
      </Blur>
      <div style={{ display: "flex", gap: 28, marginTop: 56 }}>
        {[["ქსელი", "Devnet"], ["სტატუსი", "დადასტურებულია"], ["თანხა", "ემთხვევა შეკვეთას"]].map(([k, v], i) => (
          <Blur key={k} at={30 + i * 10} style={{ background: "#fff", border: `1px solid ${C.line}`, borderRadius: 18, padding: "18px 28px",
            boxShadow: "0 10px 30px rgba(0,0,0,.08)", textAlign: "left" }}>
            <div style={{ fontSize: 16, letterSpacing: "0.18em", textTransform: "uppercase", color: C.mute, fontWeight: 600 }}>{k}</div>
            <div style={{ fontSize: 34, fontWeight: 700, marginTop: 4 }}>{v}</div>
          </Blur>
        ))}
      </div>
      <Blur at={70} style={{ fontSize: 30, color: C.ink2, marginTop: 44 }}>ტრანზაქცია Explorer-ში ჩანს. სატესტო ქსელი: რეალური ფული არ იხარჯება.</Blur>
    </AbsoluteFill>
  </Scene>
);

const Refund: React.FC = () => {
  const frame = useCurrentFrame();
  const sent = frame >= s(3);
  return (
    <Scene dark>
      <AbsoluteFill style={{ flexDirection: "row", alignItems: "center", padding: "0 140px" }}>
        <div style={{ position: "relative", width: 860, height: 900, flex: "none" }}>
          <Card at={10} width={620} style={{ left: 80, top: 260 }}>
            <CardHead icon="🧾" title="შეკვეთა · კალამი" />
            <div style={{ marginTop: 18 }}>
              <Row k="გადახდილია" v="8.00₾" />
              <Row k="სტატუსი" v={sent ? <span style={{ color: GOLD }}>მოთხოვნა გაიგზავნა</span> : "გადახდილია"} bold />
            </div>
            <div style={{ marginTop: 20, opacity: sent ? 0.4 : 1 }}><Btn ghost>თანხის დაბრუნების მოთხოვნა</Btn></div>
          </Card>
        </div>
        <div>
          <Chapter n="04" label="ყიდვის შემდეგ" dark />
          <H at={10} lines={["გადაიფიქრე?", "იმავე ბარათიდან."]} size={84} />
          <Sub at={26} dark>„მოთხოვნა გაიგზავნა“ და „თანხა დაბრუნდა“ სხვადასხვა რამეა. ზუსტად იმას ხედავ, რაც მოხდა.</Sub>
        </div>
      </AbsoluteFill>
    </Scene>
  );
};

const Wall: React.FC = () => {
  const frame = useCurrentFrame();
  const shift = interpolate(frame, [0, s(SCENES.wall)], [0, -240]);
  const second = frame >= s(2.5);
  const clips = [["rec/coffee.mp4", 3], ["rec/subscription.mp4", 2], ["rec/pen.mp4", 1]] as const;
  return (
    <Scene dark>
      <AbsoluteFill style={{ perspective: 2200, overflow: "hidden" }}>
        <div style={{ position: "absolute", left: -500, top: -420, width: 3200, display: "grid", gridTemplateColumns: "repeat(4, 1fr)", gap: 40,
          opacity: 0.5, transform: `rotateX(48deg) rotateZ(-28deg) translateY(${shift}px)` }}>
          {Array.from({ length: 16 }, (_, i) => {
            const [src, t] = clips[(i * 5) % clips.length];
            return (
              <div key={i} style={{ aspectRatio: "16 / 9", borderRadius: 24, overflow: "hidden", boxShadow: "0 30px 60px rgba(0,0,0,.5)" }}>
                <OffthreadVideo src={staticFile(src)} trimBefore={Math.round((t + (i % 3)) * 30)} muted style={{ width: "100%", height: "100%", objectFit: "cover" }} />
              </div>
            );
          })}
        </div>
        <AbsoluteFill style={{ background: "radial-gradient(60% 50% at 50% 50%, rgba(8,9,11,.78) 0, rgba(8,9,11,.25) 100%)" }} />
        <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", textAlign: "center" }}>
          {!second
            ? <Blur at={8} style={{ fontSize: 110, fontWeight: 800, letterSpacing: "-0.04em" }}>ყოველდღიური ყიდვებისთვის.</Blur>
            : <Blur at={s(2.5)} style={{ fontSize: 110, fontWeight: 800, letterSpacing: "-0.04em" }}>შენი წესებით.</Blur>}
        </AbsoluteFill>
      </AbsoluteFill>
    </Scene>
  );
};

const End: React.FC = () => (
  <Scene>
    <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", textAlign: "center" }}>
      <Wordmark at={4} size={250} />
      <Blur at={s(1.4)} style={{ fontSize: 48, fontWeight: 700, marginTop: 40, maxWidth: 1500, lineHeight: 1.3 }}>
        შენ ადგენ პირობებს. Agent Guard მათ ფარგლებში მოქმედებს.
      </Blur>
      <Blur at={s(2.4)} style={{ position: "absolute", bottom: 80, fontSize: 18, letterSpacing: "0.3em", color: C.mute, fontWeight: 600 }}>
        GAIA NATIONAL AI HACKATHON 2026 · AGENTIC PAYMENTS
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
  ["everyday", Everyday, F()],
  ["order", Order, S("from-right")],
  ["stop", Stop, F()],
  ["confirm", Confirm, S("from-bottom")],
  ["pay", Pay, F()],
  ["proof", Proof, S("from-right")],
  ["refund", Refund, F()],
  ["wall", Wall, F()],
  ["end", End, null],
];

export const PROMO3_FRAMES = ORDER.reduce((a, [k]) => a + s(SCENES[k]), 0) - T * ORDER.filter(([, , t]) => t).length;

export const Promo3: React.FC = () => (
  <AbsoluteFill style={{ background: "#08090B" }}>
    <TransitionSeries>
      {ORDER.flatMap(([key, Comp, tr]) => [
        <TransitionSeries.Sequence key={key} durationInFrames={s(SCENES[key])} name={key}><Comp /></TransitionSeries.Sequence>,
        ...(tr ? [React.cloneElement(tr as React.ReactElement, { key: `${key}-t` })] : []),
      ])}
    </TransitionSeries>
  </AbsoluteFill>
);

// საერთო კომპონენტები სხვა კომპოზიციებისთვის
export { useP, Blur, Scene, Strike, Chapter, H, Sub, BrowserClip, Card, CardHead, Row, Btn, Wordmark, Digit, GOLD, ease, clamp };
