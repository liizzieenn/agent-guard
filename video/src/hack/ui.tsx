// საერთო ელემენტები ჰაკათონის ვიდეოსთვის: ტერმინალის სტილი, HUD, ანიმაციის დამხმარეები.
import "@fontsource-variable/noto-sans-georgian/standard.css";
import React from "react";
import { AbsoluteFill, Easing, continueRender, delayRender, interpolate, staticFile, useCurrentFrame } from "remotion";

// JetBrains Mono ლათინურისთვის, ქართული ავტომატურად Noto Sans Georgian-ზე გადადის
const handle = delayRender("mono font");
const mono = new FontFace("JB Mono", `url(${staticFile("fonts/JetBrainsMono-latin.woff2")}) format("woff2")`);
mono.load().then((f) => { document.fonts.add(f); continueRender(handle); }).catch(() => continueRender(handle));

export const K = {
  bg: "#07080A", panel: "#0E1014", line: "#1E2228", text: "#E9ECF1", dim: "#7D848F",
  red: "#FF4D4F", green: "#2EE59D", amber: "#FFB020", blue: "#5AA9FF",
};
export const SANS = `"Noto Sans Georgian Variable", "Noto Sans Georgian", system-ui, sans-serif`;
export const MONO = `"JB Mono", "Noto Sans Georgian Variable", monospace`;
export const sec = (x: number) => Math.round(x * 30);

const ease = Easing.bezier(0.16, 1, 0.3, 1);
export const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
/** 0 → 1 მოცემული კადრიდან */
export const ap = (f: number, at: number, dur = 14) => interpolate(f, [at, at + dur], [0, 1], { ...clamp, easing: ease });

/** ფონი: მუქი, ბადე და სკანირების ხაზები */
export const Stage: React.FC<{ children: React.ReactNode; tint?: string }> = ({ children, tint }) => (
  <AbsoluteFill style={{ background: K.bg, color: K.text, fontFamily: SANS, overflow: "hidden" }}>
    <AbsoluteFill style={{ backgroundImage: `linear-gradient(${K.line} 1px, transparent 1px), linear-gradient(90deg, ${K.line} 1px, transparent 1px)`,
      backgroundSize: "80px 80px", opacity: 0.35 }} />
    {tint ? <AbsoluteFill style={{ background: `radial-gradient(circle at 70% 40%, ${tint}22 0%, transparent 60%)` }} /> : null}
    <AbsoluteFill>{children}</AbsoluteFill>
    <AbsoluteFill style={{ background: "repeating-linear-gradient(0deg, rgba(0,0,0,.18) 0 1px, transparent 1px 4px)", pointerEvents: "none" }} />
  </AbsoluteFill>
);

/** ტექსტი, რომელიც ქვემოდან შემოდის */
export const In: React.FC<{ at: number; dur?: number; style?: React.CSSProperties; children: React.ReactNode }> = ({ at, dur = 14, style, children }) => {
  const f = useCurrentFrame();
  return (
    <div style={{ ...style, opacity: ap(f, at, dur), translate: `0px ${interpolate(f, [at, at + dur], [36, 0], { ...clamp, easing: ease })}px` }}>
      {children}
    </div>
  );
};

/** თავის სათაური: „01 · პრობლემა“ */
export const Tag: React.FC<{ n: string; label: string; color?: string; at?: number }> = ({ n, label, color = K.green, at = 0 }) => (
  <In at={at} style={{ display: "flex", alignItems: "center", gap: 20, fontFamily: MONO, fontSize: 34, fontWeight: 700 }}>
    <span style={{ color, padding: "6px 16px", border: `2px solid ${color}`, borderRadius: 8 }}>{n}</span>
    <span style={{ color: K.dim, letterSpacing: "0.12em" }}>{label}</span>
  </In>
);

/** ტერმინალის სტრიქონი, რომელიც იბეჭდება */
export const TypeLine: React.FC<{ at: number; text: string; color?: string; cps?: number; size?: number; prefix?: string }> = (
  { at, text, color = K.text, cps = 2.2, size = 36, prefix = "›" },
) => {
  const f = useCurrentFrame();
  if (f < at) return null;
  const n = Math.min(text.length, Math.floor((f - at) * cps));
  const done = n >= text.length;
  return (
    <div style={{ fontFamily: MONO, fontSize: size, lineHeight: 1.5, color, whiteSpace: "pre-wrap" }}>
      <span style={{ color: K.dim }}>{prefix} </span>{text.slice(0, n)}
      {!done || Math.floor(f / 15) % 2 === 0 ? <span style={{ background: color, opacity: done ? 0.6 : 1 }}>&nbsp;</span> : null}
    </div>
  );
};

/** მარკერი: OK / BLOCKED / ALLOW */
export const Stamp: React.FC<{ at: number; text: string; color: string; size?: number }> = ({ at, text, color, size = 44 }) => {
  const f = useCurrentFrame();
  const p = ap(f, at, 10);
  return (
    <div style={{ display: "inline-block", fontFamily: MONO, fontWeight: 800, fontSize: size, color, padding: "10px 26px",
      border: `4px solid ${color}`, borderRadius: 12, background: `${color}14`, opacity: p,
      scale: String(interpolate(f, [at, at + 10], [1.6, 1], { ...clamp, easing: ease })), rotate: "-2deg" }}>
      {text}
    </div>
  );
};

/** HUD: ზედა ზოლი თავებით და ქვედა timecode */
export const PARTS = ["პრობლემა", "გადაწყვეტა", "შედეგი", "ტექნოლოგიები"];
export const Hud: React.FC<{ part: number }> = ({ part }) => {
  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      <div style={{ position: "absolute", top: 36, left: 64, right: 64, display: "flex", justifyContent: "space-between",
        alignItems: "center", fontFamily: MONO, fontSize: 24, color: K.dim }}>
        <div><span style={{ color: K.green }}>■</span> AGENT_GUARD <span style={{ opacity: 0.6 }}>// GAIA 2026</span></div>
        <div style={{ display: "flex", gap: 10 }}>
          {PARTS.map((p, i) => (
            <div key={p} style={{ padding: "8px 18px", borderRadius: 8, fontFamily: SANS, fontWeight: 700, fontSize: 24,
              background: i + 1 === part ? K.text : "transparent", color: i + 1 === part ? K.bg : K.dim,
              border: `2px solid ${i + 1 === part ? K.text : K.line}` }}>
              {`0${i + 1}`} {p}
            </div>
          ))}
        </div>
      </div>
    </AbsoluteFill>
  );
};

/** ბიუჯეტის ზოლი: ლიმიტის ხაზით */
export const Meter: React.FC<{ at: number; limit: number; value: number; max: number; color: string; width?: number }> = (
  { at, limit, value, max, color, width = 760 },
) => {
  const f = useCurrentFrame();
  const v = interpolate(f, [at, at + 40], [0, value], { ...clamp, easing: ease });
  return (
    <div style={{ width }}>
      <div style={{ display: "flex", justifyContent: "space-between", fontFamily: MONO, fontSize: 30, color: K.dim }}>
        <span>ბიუჯეტი</span><span style={{ color, fontWeight: 800 }}>{Math.round(v)}₾</span>
      </div>
      <div style={{ position: "relative", height: 34, borderRadius: 8, background: K.panel, border: `2px solid ${K.line}`, marginTop: 12 }}>
        <div style={{ position: "absolute", left: 0, top: 0, bottom: 0, width: `${(v / max) * 100}%`, background: color, borderRadius: 6 }} />
        <div style={{ position: "absolute", top: -14, bottom: -14, left: `${(limit / max) * 100}%`, width: 4, background: K.text }} />
        <div style={{ position: "absolute", top: 46, left: `${(limit / max) * 100}%`, translate: "-50% 0px", fontFamily: MONO,
          fontSize: 26, color: K.text, whiteSpace: "nowrap" }}>ლიმიტი {limit}₾</div>
      </div>
    </div>
  );
};

export const Panel: React.FC<{ style?: React.CSSProperties; children: React.ReactNode; border?: string }> = ({ style, children, border }) => (
  <div style={{ background: K.panel, border: `2px solid ${border ?? K.line}`, borderRadius: 18, padding: 34, ...style }}>{children}</div>
);
