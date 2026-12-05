// საერთო ნაწილები: დრო (უკან გადახვევისთვის), ფონები, ტექსტის ანიმაციები, გლიჩი, ტელეფონი
import React, { createContext, useContext } from "react";
import {
  AbsoluteFill, Easing, Img, interpolate, random, spring, staticFile, useCurrentFrame, useVideoConfig,
} from "remotion";
import { C, FONT, s } from "./theme";

export const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
export const ease = Easing.bezier(0.22, 1, 0.36, 1);

/** კადრი. TimeCtx-ით შეიძლება „გადაიხვიოს“ (Rewind სცენა). */
export const TimeCtx = createContext<number | null>(null);
export const useF = () => {
  const real = useCurrentFrame();
  const o = useContext(TimeCtx);
  return o ?? real;
};

export const useP = (start: number, dur = 18) =>
  interpolate(useF(), [start, start + dur], [0, 1], { ...clamp, easing: ease });

export const useSpring = (start: number, damping = 16, stiffness = 110) => {
  const { fps } = useVideoConfig();
  return spring({ frame: useF() - start, fps, config: { damping, stiffness } });
};

export const Blur: React.FC<{ at: number; dur?: number; y?: number; style?: React.CSSProperties; children: React.ReactNode }> = (
  { at, dur = 20, y = 24, style, children },
) => {
  const p = useP(at, dur);
  return (
    <div style={{ opacity: p, filter: `blur(${(1 - p) * 18}px)`, transform: `translateY(${(1 - p) * y}px)`, ...style }}>
      {children}
    </div>
  );
};

export const DarkBg: React.FC = () => (
  <AbsoluteFill style={{ background: "radial-gradient(80% 70% at 50% 40%, #24262B 0, #111215 60%, #08090B 100%)" }} />
);
export const LightBg: React.FC = () => (
  <AbsoluteFill style={{
    background: `radial-gradient(60% 60% at 85% 10%, #DCE6F2 0, transparent 70%),
                 radial-gradient(55% 55% at 10% 95%, #F6E9DC 0, transparent 70%), #F3F4F6`,
  }} />
);

/** სცენა: ფონი + ნელი „კამერის“ მიახლოება. */
export const Scene: React.FC<{ dark?: boolean; zoom?: number; children: React.ReactNode }> = ({ dark, zoom = 0.045, children }) => {
  const frame = useF();
  const { durationInFrames: d } = useVideoConfig();
  return (
    <AbsoluteFill style={{ fontFamily: FONT, color: dark ? "#fff" : C.ink, overflow: "hidden" }}>
      {dark ? <DarkBg /> : <LightBg />}
      <AbsoluteFill style={{ transform: `scale(${interpolate(frame, [0, d], [1, 1 + zoom])})` }}>{children}</AbsoluteFill>
    </AbsoluteFill>
  );
};

/** გადახაზვა, რომელიც მარცხნიდან იხატება. */
export const Strike: React.FC<{ at: number; color?: string; children: React.ReactNode }> = ({ at, color = "#fff", children }) => {
  const p = useP(at, 14);
  return (
    <span style={{ position: "relative", display: "inline-block", whiteSpace: "nowrap" }}>
      {children}
      <span style={{ position: "absolute", left: -6, top: "54%", height: "0.07em", width: `calc(${p * 100}% + 12px)`,
        background: color, transform: "rotate(-4deg)", transformOrigin: "left", borderRadius: 4 }} />
    </span>
  );
};

/** ტექსტის აკრეფა (სიმბოლო/კადრი). */
export const typed = (text: string, frame: number, start: number, perFrame = 1.2) =>
  text.slice(0, Math.max(0, Math.floor((frame - start) * perFrame)));

/** გლიჩი: წითელი/ცისფერი ფენები და შემთხვევითი კანკალი. strength 0–1. */
export const Glitch: React.FC<{ strength: number; seed?: string; children: React.ReactNode; style?: React.CSSProperties }> = (
  { strength, seed = "g", children, style },
) => {
  const f = useF();
  const r = (k: string) => (random(`${seed}-${k}-${Math.floor(f / 2)}`) - 0.5) * 2;
  const on = strength > 0 && random(`${seed}-on-${Math.floor(f / 3)}`) < 0.35 + strength * 0.5;
  const dx = on ? r("x") * 14 * strength : 0;
  const dy = on ? r("y") * 4 * strength : 0;
  const clip = on ? Math.abs(r("c")) * 60 : 0;
  return (
    <span style={{ position: "relative", display: "inline-block", ...style }}>
      <span style={{ position: "absolute", inset: 0, color: "#FF2D55", transform: `translate(${dx}px, ${dy}px)`,
        opacity: on ? 0.8 : 0, clipPath: `inset(${clip}% 0 ${Math.max(0, 70 - clip)}% 0)`, mixBlendMode: "screen" }}>{children}</span>
      <span style={{ position: "absolute", inset: 0, color: "#00E5FF", transform: `translate(${-dx}px, ${-dy}px)`,
        opacity: on ? 0.8 : 0, clipPath: `inset(${Math.max(0, 50 - clip)}% 0 ${clip / 2}% 0)`, mixBlendMode: "screen" }}>{children}</span>
      <span style={{ position: "relative", transform: `translateX(${on ? r("m") * 3 : 0}px)`, display: "inline-block" }}>{children}</span>
    </span>
  );
};

/** ტელეფონის დაბლოკილი ეკრანი შეტყობინებებით. */
export const Phone: React.FC<{ at: number; time?: string; children: React.ReactNode; tone?: "bad" | "ok" }> = (
  { at, time = "18:42", children, tone },
) => {
  const p = useSpring(at, 18, 90);
  const glow = tone === "bad" ? "rgba(220,38,38,.45)" : tone === "ok" ? "rgba(5,150,105,.4)" : "rgba(255,255,255,.08)";
  return (
    <div style={{ width: 480, height: 940, borderRadius: 80, padding: 14, background: "#1A1B1F", flex: "none",
      transform: `translateY(${(1 - p) * 300}px) rotate(${(1 - p) * 6}deg)`, opacity: Math.min(1, p * 1.3),
      boxShadow: `0 80px 160px rgba(0,0,0,.6), 0 0 120px ${glow}, inset 0 0 0 2px #2C2E33` }}>
      <div style={{ position: "relative", width: "100%", height: "100%", borderRadius: 72, overflow: "hidden",
        background: "linear-gradient(160deg, #1E293B 0%, #0F172A 45%, #052E2B 100%)", fontFamily: FONT, color: "#fff" }}>
        <div style={{ position: "absolute", top: 18, left: "50%", width: 130, height: 36, marginLeft: -65, borderRadius: 20, background: "#000" }} />
        <div style={{ textAlign: "center", marginTop: 90, fontSize: 24, opacity: .8 }}>შაბათი, 5 დეკემბერი</div>
        <div style={{ textAlign: "center", fontSize: 124, fontWeight: 700, letterSpacing: "-0.04em", lineHeight: 1.05 }}>{time}</div>
        <div style={{ position: "absolute", left: 18, right: 18, top: 360, display: "grid", gap: 14 }}>{children}</div>
      </div>
    </div>
  );
};

export const Notice: React.FC<{ at: number; title: string; body: React.ReactNode; tone?: "bad" | "ok" | "info" }> = (
  { at, title, body, tone = "info" },
) => {
  const p = useSpring(at, 14, 140);
  const mark = { bad: C.red, ok: C.green, info: "#2563EB" }[tone];
  return (
    <div style={{ background: "rgba(255,255,255,.16)", backdropFilter: "blur(20px)", borderRadius: 30, padding: "20px 22px",
      display: "flex", gap: 16, opacity: p, transform: `translateY(${(1 - p) * -60}px) scale(${0.9 + p * 0.1})`,
      border: "1px solid rgba(255,255,255,.15)" }}>
      <div style={{ width: 54, height: 54, borderRadius: 14, background: "#00A3E0", flex: "none", display: "grid", placeItems: "center",
        fontSize: 20, fontWeight: 800, color: "#fff" }}>TBC</div>
      <div style={{ flex: 1 }}>
        <div style={{ display: "flex", justifyContent: "space-between", fontSize: 21, opacity: .75 }}>
          <span>{title}</span><span>ახლა</span>
        </div>
        <div style={{ fontSize: 25, lineHeight: 1.35, marginTop: 4, borderLeft: `4px solid ${mark}`, paddingLeft: 10 }}>{body}</div>
      </div>
    </div>
  );
};

/** UI-ის სკრინშოტი, რომელიც „ამოფრინდება“. */
export const Float: React.FC<{ src: string; width: number; at: number; style?: React.CSSProperties; rot?: number }> = (
  { src, width, at, style, rot = 0 },
) => {
  const f = useF();
  const p = useSpring(at, 16, 90);
  const bob = Math.sin((f - at) / 22) * 6;
  return (
    <div style={{ position: "absolute", width, opacity: Math.min(1, p * 1.4), ...style,
      transform: `translateY(${(1 - p) * 120 + bob}px) scale(${0.9 + p * 0.1}) rotate(${rot}deg)`,
      filter: `blur(${(1 - Math.min(1, p)) * 10}px)` }}>
      <Img src={staticFile(src)} style={{ width: "100%", borderRadius: 26, display: "block",
        boxShadow: "0 50px 100px rgba(0,0,0,.35), 0 10px 24px rgba(0,0,0,.10)" }} />
    </div>
  );
};

/** ლოგო: ვიწრო, მძიმე შრიფტი; ასოები სათითაოდ შემოდის. */
export const Wordmark: React.FC<{ at: number; size: number; color?: string }> = ({ at, size, color }) => {
  const frame = useF();
  const text = "Agent Guard.";
  return (
    <div style={{ fontSize: size, fontWeight: 900, letterSpacing: "-0.02em", lineHeight: 1, color,
      fontVariationSettings: '"wdth" 62.5, "wght" 900', display: "flex", justifyContent: "center" }}>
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

/** თავის ნიშანი: „01 —— მანდატი“. */
export const Chapter: React.FC<{ n: string; label: string; dark?: boolean; at?: number }> = ({ n, label, dark, at = 4 }) => (
  <Blur at={at} style={{ display: "flex", alignItems: "center", gap: 18, fontSize: 22, fontWeight: 600,
    letterSpacing: "0.22em", color: dark ? "#9AA0A8" : C.mute, textTransform: "uppercase" }}>
    <span style={{ color: dark ? "#fff" : C.ink }}>{n}</span>
    <span style={{ width: 70, height: 2, background: dark ? "#555" : "#C9CDD3" }} />
    {label}
  </Blur>
);

export { s };
