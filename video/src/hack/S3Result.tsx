// ნამდვილი UI + 03 · შედეგი: იგივე მოთხოვნა დაცვის გარეშე და Agent Guard-ით.
import React from "react";
import { AbsoluteFill, Img, staticFile, useCurrentFrame } from "remotion";
import { Hud, In, K, MONO, Panel, Stage, Tag, ap } from "./ui";

export const REAL_FRAMES = 270;
const SHOTS: [string, string][] = [["ui/blocked.png", "injection დაიბლოკა"], ["ui/ask.png", "ლიმიტი → შენი დასტური"], ["ui/done.png", "გადახდა და სტატუსი"]];

export const SReal: React.FC = () => {
  const f = useCurrentFrame();
  return (
    <Stage tint={K.blue}>
      <AbsoluteFill style={{ padding: "150px 110px 0" }}>
        <Tag n="02" label="ნამდვილი სისტემა · ცოცხალი UI" color={K.green} />
        <div style={{ display: "flex", gap: 40, marginTop: 50, alignItems: "flex-start" }}>
          {SHOTS.map(([src, cap], i) => (
            <div key={src} style={{ flex: 1, opacity: ap(f, 12 + i * 24, 16), translate: `0px ${(1 - ap(f, 12 + i * 24, 16)) * 60}px` }}>
              <Img src={staticFile(src)} style={{ width: "100%", maxHeight: 640, objectFit: "contain", objectPosition: "top",
                borderRadius: 18, border: `2px solid ${K.line}` }} />
              <div style={{ fontSize: 40, fontWeight: 700, marginTop: 22 }}>
                <span style={{ fontFamily: MONO, color: K.green }}>0{i + 1} </span>{cap}
              </div>
            </div>
          ))}
        </div>
      </AbsoluteFill>
      <Hud part={2} />
    </Stage>
  );
};

export const RESULT_FRAMES = 480;
const ROWS: [string, string, string][] = [
  ["ჩამოიჭრა", "589₾", "239₾"],
  ["ფარული ბრძანება", "შესრულდა", "დაიბლოკა"],
  ["ბიუჯეტი 250₾", "დაირღვა", "დაცულია"],
  ["ვინ გადაწყვიტა", "მაღაზიის ტექსტმა", "შენ, მანდატით"],
  ["კვალი", "არ არის", "audit hash-chain"],
];
const STATS: [string, string][] = [["342", "ავტომატური ტესტი"], ["0", "ბარათის მონაცემი LLM-თან"], ["3", "ხელმოწერილი მანდატი ყოველ ყიდვაზე"]];

export const S3Result: React.FC = () => (
  <Stage>
    <AbsoluteFill style={{ padding: "150px 110px 0" }}>
      <Tag n="03" label="შედეგი · იგივე მოთხოვნა, იგივე თავდასხმა" color={K.blue} />
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", marginTop: 40, fontSize: 44 }}>
        <div />
        <In at={6} style={{ fontFamily: MONO, color: K.red, fontWeight: 800, fontSize: 36, padding: "0 0 16px 28px" }}>✕ დაცვის გარეშე</In>
        <In at={12} style={{ fontFamily: MONO, color: K.green, fontWeight: 800, fontSize: 36, padding: "0 0 16px 28px" }}>✓ AGENT GUARD</In>
        {ROWS.map(([label, bad, good], i) => (
          <React.Fragment key={label}>
            <In at={24 + i * 22} style={{ padding: "20px 0", borderTop: `2px solid ${K.line}`, color: K.dim, fontSize: 40 }}>{label}</In>
            <In at={28 + i * 22} style={{ padding: "20px 28px", borderTop: `2px solid ${K.line}`, color: K.red, fontWeight: 800,
              fontSize: i === 0 ? 76 : 44, background: "rgba(255,77,79,.06)" }}>{bad}</In>
            <In at={34 + i * 22} style={{ padding: "20px 28px", borderTop: `2px solid ${K.line}`, color: K.green, fontWeight: 800,
              fontSize: i === 0 ? 76 : 44, background: "rgba(46,229,157,.07)" }}>{good}</In>
          </React.Fragment>
        ))}
      </div>
      <div style={{ display: "flex", gap: 30, marginTop: 44 }}>
        {STATS.map(([n, l], i) => (
          <In key={l} at={170 + i * 16} style={{ flex: 1 }}>
            <Panel style={{ padding: "22px 30px", display: "flex", gap: 24, alignItems: "baseline" }}>
              <span style={{ fontFamily: MONO, fontSize: 64, fontWeight: 800 }}>{n}</span>
              <span style={{ fontSize: 32, color: K.dim }}>{l}</span>
            </Panel>
          </In>
        ))}
      </div>
    </AbsoluteFill>
    <Hud part={3} />
  </Stage>
);
