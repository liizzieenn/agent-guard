// სათაური, 04 · ტექნოლოგიები და დასასრული.
import React from "react";
import { AbsoluteFill, interpolate, useCurrentFrame } from "remotion";
import { Hud, In, K, MONO, Panel, Stage, Tag, TypeLine, ap, clamp } from "./ui";

export const TITLE_FRAMES = 150;
export const STitle: React.FC = () => {
  const f = useCurrentFrame();
  return (
    <Stage tint={K.green}>
      <AbsoluteFill style={{ justifyContent: "center", padding: "0 140px" }}>
        <TypeLine at={4} text="./agent_guard --protect payments" color={K.green} size={40} prefix="$" cps={2.6} />
        <div style={{ fontFamily: MONO, fontSize: 210, fontWeight: 800, letterSpacing: "-0.05em", marginTop: 30, lineHeight: 1,
          opacity: ap(f, 50, 12), filter: `blur(${interpolate(f, [50, 62], [14, 0], clamp)}px)` }}>
          AGENT<span style={{ color: K.green }}>_</span>GUARD
        </div>
        <In at={74} style={{ fontSize: 64, fontWeight: 700, marginTop: 36 }}>
          AI აგენტი იხდის. <span style={{ color: K.green }}>მხოლოდ შენი წესებით.</span>
        </In>
        <In at={96} style={{ fontFamily: MONO, fontSize: 28, color: K.dim, marginTop: 60, letterSpacing: "0.1em" }}>
          GAIA NATIONAL AI HACKATHON 2026 · AGENTIC PAYMENTS & AI E-COMMERCE
        </In>
      </AbsoluteFill>
    </Stage>
  );
};

export const TECH_FRAMES = 420;
const STACK: [string, string][] = [
  ["Claude", "tool calling, ქართული საუბარი"],
  ["MCP", "4 მაღაზია, ერთი პროტოკოლი"],
  ["AP2-სტილის მანდატები", "Intent → Cart → Payment, HMAC"],
  ["Agent Firewall", "inspect · decide · human-in-the-loop"],
  ["TBC Checkout", "sandbox / mock, callback, refund"],
  ["Audit log", "hash-chain, ყოველი ქმედება"],
];

export const S4Tech: React.FC = () => (
  <Stage tint={K.blue}>
    <AbsoluteFill style={{ padding: "150px 110px 0" }}>
      <Tag n="04" label="ტექნოლოგიები" color={K.blue} />
      <In at={6} style={{ fontSize: 76, fontWeight: 800, letterSpacing: "-0.03em", marginTop: 36, lineHeight: 1.12 }}>
        5 დამოუკიდებელი სერვისი. <span style={{ color: K.green }}>Firewall აგენტს არ ენდობა.</span>
      </In>
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: 22, marginTop: 34 }}>
        {STACK.map(([t, d], i) => (
          <In key={t} at={30 + i * 12}>
            <Panel border={t === "Agent Firewall" ? K.green : undefined} style={{ minHeight: 168, padding: 28 }}>
              <div style={{ fontFamily: MONO, fontSize: 40, fontWeight: 800, color: t === "Agent Firewall" ? K.green : K.text }}>{t}</div>
              <div style={{ fontSize: 34, color: K.dim, marginTop: 14, lineHeight: 1.35 }}>{d}</div>
            </Panel>
          </In>
        ))}
      </div>
      <In at={130} style={{ fontFamily: MONO, fontSize: 30, color: K.dim, marginTop: 28 }}>
        Python · FastAPI · Pydantic · MCP SDK · Streamlit · SQLite · რეალური ფული არ გამოიყენება
      </In>
    </AbsoluteFill>
    <Hud part={4} />
  </Stage>
);

export const END_FRAMES = 180;
export const SEnd: React.FC = () => (
  <Stage tint={K.green}>
    <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", textAlign: "center" }}>
      <In at={4} style={{ fontFamily: MONO, fontSize: 170, fontWeight: 800, letterSpacing: "-0.05em" }}>
        AGENT<span style={{ color: K.green }}>_</span>GUARD
      </In>
      <In at={20} style={{ fontSize: 72, fontWeight: 800, marginTop: 30 }}>აგენტი ყიდულობს. შენ აკონტროლებ.</In>
      <In at={44} style={{ fontSize: 40, color: K.dim, marginTop: 40 }}>ლიზი · ოთო · ანრი</In>
      <In at={60} style={{ fontFamily: MONO, fontSize: 28, color: K.dim, marginTop: 30, letterSpacing: "0.1em" }}>
        GAIA NATIONAL AI HACKATHON 2026
      </In>
    </AbsoluteFill>
  </Stage>
);
