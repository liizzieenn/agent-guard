// 2-წუთიანი დემო ეკრანის ჩანაწერებზე: 7 სეგმენტი + ბოლო კადრი. განრიგი და ჩანაწერები: ./shots.ts
import React from "react";
import { AbsoluteFill, Audio, OffthreadVideo, Sequence, interpolate, staticFile, useCurrentFrame } from "remotion";
import { K, MONO, SANS, Stage, ap, clamp, sec } from "../hack/ui";
import { COFFEE_IS_EXAMPLE, END_FROM, END_LINE, HAS_CANCEL_SHOT, SEGMENTS, Segment, Shot, TOTAL_SECONDS, VOICEOVER } from "./shots";

export const DEMO2_FRAMES = sec(TOTAL_SECONDS);
const TONE = { amber: K.amber, green: K.green, blue: K.blue, gray: K.dim };
const tc = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

// ---------- კადრი: ჩანაწერი ან ჩასაწერის ბარათი ----------

const Placeholder: React.FC<{ shot: Shot }> = ({ shot }) => (
  <Stage>
    <AbsoluteFill style={{ alignItems: "center", justifyContent: "center" }}>
      <div style={{ width: 1500, padding: "60px 70px", borderRadius: 28, border: `4px dashed ${K.line}`, background: "rgba(14,16,20,.7)" }}>
        <div style={{ fontFamily: MONO, fontSize: 30, color: K.dim }}>
          ● ჩასაწერი კადრი {shot.id} · {tc(shot.from)}–{tc(shot.to)} ({(shot.to - shot.from).toFixed(1)} წმ)
        </div>
        <div style={{ fontSize: 54, fontWeight: 700, marginTop: 26, lineHeight: 1.3 }}>{shot.todo}</div>
        <div style={{ fontFamily: MONO, fontSize: 24, color: K.dim, marginTop: 30 }}>
          shots.ts → clip: {"{"} file: "rec/….mp4", at: წამი {"}"}
        </div>
      </div>
    </AbsoluteFill>
  </Stage>
);

const ShotView: React.FC<{ shot: Shot }> = ({ shot }) =>
  shot.clip ? (
    <AbsoluteFill style={{ background: "#000" }}>
      <OffthreadVideo src={staticFile(shot.clip.file)} trimBefore={sec(shot.clip.at)} muted
        style={{ width: "100%", height: "100%", objectFit: "contain" }} />
    </AbsoluteFill>
  ) : <Placeholder shot={shot} />;

// ---------- წარწერები ----------

const Chip: React.FC<{ at: number; text: string; color: string; size?: number; style?: React.CSSProperties }> = (
  { at, text, color, size = 34, style },
) => {
  const f = useCurrentFrame();
  const p = ap(f, at, 10);
  return (
    <div style={{ display: "inline-flex", alignItems: "center", gap: 14, padding: "12px 26px", borderRadius: 40,
      background: "rgba(7,8,10,.86)", border: `3px solid ${color}`, color: K.text, fontFamily: SANS, fontWeight: 700,
      fontSize: size, opacity: p, scale: String(interpolate(f, [at, at + 10], [0.85, 1], clamp)), ...style }}>
      <span style={{ width: 14, height: 14, borderRadius: 7, background: color }} />{text}
    </div>
  );
};

const SegmentTag: React.FC<{ n: number; title: string }> = ({ n, title }) => {
  const f = useCurrentFrame();
  return (
    <div style={{ position: "absolute", top: 36, left: 40, display: "flex", gap: 14, alignItems: "center", opacity: ap(f, 0, 10),
      padding: "10px 22px", borderRadius: 12, background: "rgba(7,8,10,.82)", color: K.text, fontFamily: SANS, fontSize: 26, fontWeight: 700 }}>
      <span style={{ fontFamily: MONO, color: K.green }}>{n}/7</span>{title}
    </div>
  );
};

/** სუბტიტრები: წინადადებები სეგმენტში ნაწილდება სიგრძის მიხედვით */
const Captions: React.FC<{ seg: Segment; lines: string[] }> = ({ seg, lines }) => {
  const f = useCurrentFrame();
  const total = sec(seg.to - seg.from);
  const weights = lines.map((l) => l.length + 12);
  const sum = weights.reduce((a, b) => a + b, 0);
  let acc = 0;
  const spans = seg.voAt && seg.voAt.length === lines.length
    ? lines.map((l, i) => ({ l, start: sec(seg.voAt![i]), end: i + 1 < lines.length ? sec(seg.voAt![i + 1]) : total }))
    : lines.map((l, i) => {
      const start = Math.round((acc / sum) * total);
      acc += weights[i];
      return { l, start, end: Math.round((acc / sum) * total) };
    });
  const cur = spans.find((s) => f >= s.start && f < s.end) ?? spans[spans.length - 1];
  const p = Math.min(ap(f, cur.start, 6), interpolate(f, [cur.end - 6, cur.end], [1, 0], clamp));
  return (
    <div style={{ position: "absolute", left: 0, right: 0, bottom: 50, display: "flex", justifyContent: "center" }}>
      <div style={{ maxWidth: 1560, padding: "16px 34px", borderRadius: 16, background: "rgba(7,8,10,.84)", color: "#fff",
        fontFamily: SANS, fontSize: 44, fontWeight: 600, lineHeight: 1.3, textAlign: "center", opacity: p }}>{cur.l}</div>
    </div>
  );
};

// ---------- სეგმენტების საკუთარი გრაფიკა ----------

/** 4: მარტივი ანგარიში კადრზე */
const MathCard: React.FC = () => {
  const f = useCurrentFrame();
  const row = (at: number, children: React.ReactNode, color = K.text) => (
    <div style={{ opacity: ap(f, at, 10), translate: `0px ${(1 - ap(f, at, 10)) * 20}px`, color, marginTop: 14 }}>{children}</div>
  );
  return (
    <div style={{ position: "absolute", right: 60, top: 150, width: 760, padding: "34px 44px", whiteSpace: "nowrap", borderRadius: 24,
      background: "rgba(7,8,10,.92)", border: `3px solid ${K.line}`, fontFamily: SANS, fontSize: 44, fontWeight: 700,
      opacity: interpolate(f, [sec(19) - 10, sec(19)], [1, 0], clamp) }}>
      {row(sec(1), <>კალამი <b>3 ₾</b> + მიტანა <b>5 ₾</b></>)}
      {row(sec(3), <span style={{ fontSize: 76 }}>= 8 ₾</span>)}
      {row(sec(6.5), <>მანდატის ლიმიტი: <span style={{ color: K.amber }}>3 ₾</span></>)}
      {row(sec(10), <>✕ გადახდა არ გაიგზავნა</>, K.red)}
    </div>
  );
};

const Proof: React.FC = () => (
  <div style={{ position: "absolute", right: 60, top: 150, display: "grid", gap: 18, justifyItems: "end" }}>
    <Chip at={sec(2)} text="Solana Devnet" color={K.blue} />
    <Chip at={sec(4.5)} text="დადასტურებულია" color={K.green} />
    <Chip at={sec(7)} text="თანხა ემთხვევა შეკვეთას" color={K.green} />
  </div>
);

const SegmentOverlay: React.FC<{ i: number }> = ({ i }) => {
  if (i === 3) return <MathCard />;
  if (i === 4) return <div style={{ position: "absolute", right: 60, top: 150 }}><Chip at={sec(3)} text="Devnet · სატესტო ფული" color={K.blue} /></div>;
  if (i === 5) return <Proof />;
  return null;
};

// ---------- ბოლო კადრი ----------

const EndCard: React.FC = () => {
  const f = useCurrentFrame();
  return (
    <Stage tint={K.green}>
      <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", textAlign: "center" }}>
        <div style={{ fontFamily: MONO, fontSize: 170, fontWeight: 800, letterSpacing: "-0.05em", opacity: ap(f, 2, 14),
          filter: `blur(${interpolate(f, [2, 16], [12, 0], clamp)}px)` }}>
          AGENT<span style={{ color: K.green }}>_</span>GUARD
        </div>
        <div style={{ fontSize: 62, fontWeight: 700, marginTop: 34, maxWidth: 1500, lineHeight: 1.25, opacity: ap(f, 20, 14) }}>
          {END_LINE}
        </div>
      </AbsoluteFill>
    </Stage>
  );
};

// ---------- კომპოზიცია ----------

export const Demo2: React.FC = () => (
  <AbsoluteFill style={{ background: K.bg }}>
    {SEGMENTS.map((seg, i) => {
      const lines = i === 6 && !HAS_CANCEL_SHOT ? seg.vo.slice(1) : seg.vo;
      return (
        <Sequence key={seg.title} from={sec(seg.from)} durationInFrames={sec(seg.to - seg.from)} name={`${i + 1} ${seg.title}`}>
          {seg.shots.map((sh) => (
            <Sequence key={sh.id} from={sec(sh.from - seg.from)} durationInFrames={sec(sh.to - sh.from)} name={sh.id}>
              <ShotView shot={sh} />
              {sh.label ? (
                <div style={{ position: "absolute", top: 120, left: 0, right: 0, display: "flex", justifyContent: "center" }}>
                  <Chip at={2} text={sh.label.text} color={TONE[sh.label.tone]} size={58} />
                </div>
              ) : null}
              {sh.id === "2b" && COFFEE_IS_EXAMPLE ? (
                <div style={{ position: "absolute", top: 120, right: 60 }}><Chip at={4} text="გამოყენების მაგალითი" color={K.amber} /></div>
              ) : null}
            </Sequence>
          ))}
          <SegmentOverlay i={i} />
          <SegmentTag n={i + 1} title={seg.title} />
          <Captions seg={seg} lines={lines} />
        </Sequence>
      );
    })}
    <Sequence from={sec(END_FROM)} durationInFrames={sec(TOTAL_SECONDS - END_FROM)} name="ბოლო კადრი"><EndCard /></Sequence>
    {VOICEOVER ? <Audio src={staticFile(VOICEOVER)} /> : null}
  </AbsoluteFill>
);
