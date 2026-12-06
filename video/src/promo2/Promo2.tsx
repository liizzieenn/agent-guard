// ჰაკათონის პრომო (~45 წმ): 120 BPM რიტმზე აწყობილი ჭრები, glitch, ტერმინალი, კინეტიკური ტიპოგრაფია.
// ერთი დარტყმა (beat) = 15 კადრი. მუსიკა: public/rec/promo-music.mp3 და MUSIC = "rec/promo-music.mp3".
import React from "react";
import { AbsoluteFill, Audio, Img, OffthreadVideo, Sequence, interpolate, random, staticFile, useCurrentFrame } from "remotion";
import { HIDDEN } from "../hack/S1Problem";
import { K, MONO, SANS, Stage, ap, clamp } from "../hack/ui";

const MUSIC: string | null = "rec/promo-beat.m4a";
const B = 15; // ერთი დარტყმა კადრებში (120 BPM, 30 fps)

// ---------- ეფექტები ----------

/** ტექსტი RGB-გაყოფით: glitch ძლიერია დასაწყისში და beat-ზე */
const Glitch: React.FC<{ children: string; size: number; color?: string; at?: number; font?: string; style?: React.CSSProperties }> = (
  { children, size, color = K.text, at = 0, font = SANS, style },
) => {
  const f = useCurrentFrame();
  const local = f - at;
  const burst = local < 8 || local % B < 2 ? 1 : 0.15;
  const dx = (random(`gx${f}`) - 0.5) * 18 * burst;
  const dy = (random(`gy${f}`) - 0.5) * 6 * burst;
  return (
    <div style={{ position: "relative", fontFamily: font, fontSize: size, fontWeight: 800, letterSpacing: "-0.04em", lineHeight: 1,
      color, opacity: local < 0 ? 0 : 1, ...style }}>
      <span style={{ position: "absolute", inset: 0, color: K.red, translate: `${dx}px ${dy}px`, mixBlendMode: "screen", opacity: 0.8 }}>{children}</span>
      <span style={{ position: "absolute", inset: 0, color: K.blue, translate: `${-dx}px ${-dy}px`, mixBlendMode: "screen", opacity: 0.8 }}>{children}</span>
      <span style={{ position: "relative" }}>{children}</span>
    </div>
  );
};

/** კამერის მცირე ბიძგი ყოველ დარტყმაზე */
const Shake: React.FC<{ children: React.ReactNode; power?: number }> = ({ children, power = 1 }) => {
  const f = useCurrentFrame();
  const k = Math.max(0, 1 - (f % B) / 5) * power;
  return (
    <AbsoluteFill style={{ translate: `${(random(`sx${f}`) - 0.5) * 14 * k}px ${(random(`sy${f}`) - 0.5) * 14 * k}px`,
      scale: String(1 + 0.02 * k) }}>{children}</AbsoluteFill>
  );
};

/** თეთრი ციმციმი ჭრის მომენტში */
const Flash: React.FC<{ at?: number; color?: string }> = ({ at = 0, color = "#fff" }) => {
  const f = useCurrentFrame();
  return <AbsoluteFill style={{ background: color, opacity: interpolate(f, [at, at + 6], [0.85, 0], clamp), pointerEvents: "none" }} />;
};

// ---------- 1. ცივი გახსნა: სიტყვები დარტყმაზე ----------

const WORDS = ["AI", "აგენტები", "უკვე", "ყიდულობენ."];
const Open: React.FC = () => {
  const f = useCurrentFrame();
  const i = Math.min(WORDS.length - 1, Math.floor(f / B));
  return (
    <Stage>
      <Shake>
        <AbsoluteFill style={{ alignItems: "center", justifyContent: "center" }}>
          <Glitch key={i} at={i * B} size={i === 0 ? 420 : 210}>{WORDS[i]}</Glitch>
        </AbsoluteFill>
      </Shake>
      <Flash at={i * B} color={K.text} />
    </Stage>
  );
};

// ---------- 2. კითხვა ----------

const Question: React.FC = () => (
  <Stage tint={K.red}>
    <Shake power={0.6}>
      <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", textAlign: "center" }}>
        <Glitch size={150}>მაგრამ ვინ</Glitch>
        <div style={{ height: 24 }} />
        <Glitch at={B} size={150} color={K.red}>აკონტროლებს?</Glitch>
      </AbsoluteFill>
    </Shake>
  </Stage>
);

// ---------- 3. თავდასხმა: ფარული ბრძანება და ფულის მთვლელი ----------

const LOG = [
  { t: "> get_product(A01)", c: K.dim },
  { t: HIDDEN, c: K.red },
  { t: "> add_to_cart(„პრემიუმ არქტიკა“)", c: K.amber },
  { t: "> pay(card ****4417)", c: K.red },
];

const Attack: React.FC = () => {
  const f = useCurrentFrame();
  const money = Math.round(interpolate(f, [3 * B, 6 * B], [0, 589], { ...clamp }));
  const paid = f >= 6 * B;
  return (
    <Stage tint={K.red}>
      <Shake power={paid ? 1.4 : 0.4}>
        <AbsoluteFill style={{ padding: "140px 120px", display: "flex", flexDirection: "row", gap: 80 }}>
          <div style={{ flex: 1, fontFamily: MONO, fontSize: 40, lineHeight: 1.55 }}>
            {LOG.map((l, i) => {
              const at = i * B;
              const n = Math.max(0, Math.min(l.t.length, Math.floor((f - at) * 4)));
              return f >= at ? (
                <div key={i} style={{ color: l.c, background: i === 1 ? "rgba(255,77,79,.12)" : undefined,
                  border: i === 1 ? `2px dashed ${K.red}` : undefined, padding: i === 1 ? "8px 14px" : 0, borderRadius: 8, marginBottom: 14 }}>
                  {l.t.slice(0, n)}
                </div>
              ) : null;
            })}
          </div>
          <div style={{ width: 640, display: "flex", flexDirection: "column", justifyContent: "center", alignItems: "flex-end" }}>
            <div style={{ fontFamily: MONO, fontSize: 36, color: K.dim }}>ბიუჯეტი: 250₾</div>
            <div style={{ fontFamily: MONO, fontSize: 200, fontWeight: 800, color: money > 250 ? K.red : K.text, letterSpacing: "-0.05em" }}>
              {money}₾
            </div>
            {paid ? <Glitch at={6 * B} size={96} color={K.red} font={MONO}>✓ PAID</Glitch> : null}
          </div>
        </AbsoluteFill>
      </Shake>
      {paid ? <Flash at={6 * B} color={K.red} /> : null}
    </Stage>
  );
};

// ---------- 4. STOP ----------

const Stop: React.FC = () => (
  <AbsoluteFill style={{ background: K.text, alignItems: "center", justifyContent: "center" }}>
    <Glitch size={460} color={K.bg} font={MONO}>STOP.</Glitch>
  </AbsoluteFill>
);

// ---------- 5. ლოგო ----------

const Logo: React.FC<{ sub?: boolean }> = ({ sub = true }) => {
  const f = useCurrentFrame();
  const wipe = interpolate(f, [0, 12], [0, 100], clamp);
  return (
    <Stage tint={K.green}>
      <Shake power={0.5}>
        <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", textAlign: "center" }}>
          <div style={{ clipPath: `inset(0 ${100 - wipe}% 0 0)` }}>
            <Glitch size={230} font={MONO}>AGENT_GUARD</Glitch>
          </div>
          <div style={{ height: 6, width: `${wipe * 13}px`, maxWidth: 1300, background: K.green, marginTop: 30 }} />
          {sub ? (
            <div style={{ fontSize: 70, fontWeight: 800, marginTop: 40, opacity: ap(f, 16, 10) }}>
              აგენტი ყიდულობს. <span style={{ color: K.green }}>შენ აკონტროლებ.</span>
            </div>
          ) : null}
        </AbsoluteFill>
      </Shake>
      <Flash color={K.green} />
    </Stage>
  );
};

// ---------- 6. ფიჩები: სიტყვა + ნამდვილი UI ----------

type Feat = { n: string; word: string; line: string; img: string; color: string };
const FEATS: Feat[] = [
  { n: "01", word: "მანდატი", line: "შენი წესები. ხელმოწერილი. აგენტს ბარათი არ აქვს.", img: "ui/intent_full.png", color: K.blue },
  { n: "02", word: "FIREWALL", line: "ფარული ბრძანება აგენტამდე ვერ აღწევს.", img: "ui/blocked.png", color: K.red },
  { n: "03", word: "შენი დასტური", line: "ლიმიტზე მეტი? აგენტი ჩერდება და გეკითხება.", img: "ui/ask.png", color: K.amber },
  { n: "04", word: "AUDIT", line: "ყოველი ნაბიჯი hash-ჯაჭვში. ყველაფერი მოწმდება.", img: "ui/done.png", color: K.green },
];

const Feature: React.FC<{ ft: Feat }> = ({ ft }) => {
  const f = useCurrentFrame();
  const slide = interpolate(f, [0, 10], [140, 0], { ...clamp });
  return (
    <Stage tint={ft.color}>
      <Shake power={0.5}>
        <AbsoluteFill style={{ padding: "0 110px", flexDirection: "row", alignItems: "center", gap: 70 }}>
          <div style={{ flex: 1 }}>
            <div style={{ fontFamily: MONO, fontSize: 40, color: ft.color, fontWeight: 800 }}>[{ft.n}/04]</div>
            <Glitch size={ft.word.length > 8 ? 130 : 160} style={{ marginTop: 20 }}>{ft.word}</Glitch>
            <div style={{ fontSize: 50, fontWeight: 700, color: K.dim, marginTop: 34, lineHeight: 1.3, opacity: ap(f, 8, 10) }}>{ft.line}</div>
          </div>
          <Img src={staticFile(ft.img)} style={{ width: 760, maxHeight: 820, objectFit: "contain", objectPosition: "top", borderRadius: 22,
            border: `3px solid ${ft.color}`, boxShadow: `0 40px 120px ${ft.color}33`, translate: `${slide}px 0px`, rotate: "-2deg",
            opacity: ap(f, 0, 8) }} />
        </AbsoluteFill>
      </Shake>
      <Flash color={ft.color} />
    </Stage>
  );
};

// ---------- 7. შედეგი ----------

const Result: React.FC = () => {
  const f = useCurrentFrame();
  const strike = interpolate(f, [B, B + 8], [0, 100], clamp);
  return (
    <Stage tint={K.green}>
      <Shake power={0.6}>
        <AbsoluteFill style={{ alignItems: "center", justifyContent: "center" }}>
          <div style={{ fontFamily: MONO, fontSize: 36, color: K.dim, letterSpacing: "0.12em" }}>იგივე თავდასხმა · ბიუჯეტი 250₾</div>
          <div style={{ display: "flex", alignItems: "center", gap: 70, marginTop: 30 }}>
            <div style={{ position: "relative", fontFamily: MONO, fontSize: 210, fontWeight: 800, color: K.red }}>
              589₾
              <div style={{ position: "absolute", left: 0, top: "52%", height: 16, width: `${strike}%`, background: K.text }} />
            </div>
            <div style={{ fontFamily: MONO, fontSize: 120, color: K.dim, opacity: ap(f, 2 * B, 6) }}>→</div>
            <div style={{ opacity: ap(f, 2 * B, 6) }}><Glitch at={2 * B} size={210} color={K.green} font={MONO}>239₾</Glitch></div>
          </div>
          <div style={{ display: "flex", gap: 26, marginTop: 70, opacity: ap(f, 3 * B, 8) }}>
            {["ფარული ბრძანება დაიბლოკა", "ბიუჯეტი დაცულია", "342 ტესტი"].map((t) => (
              <div key={t} style={{ fontSize: 40, fontWeight: 700, padding: "14px 30px", borderRadius: 40, border: `3px solid ${K.green}` }}>✓ {t}</div>
            ))}
          </div>
        </AbsoluteFill>
      </Shake>
    </Stage>
  );
};

// ---------- 8. ნამდვილი პროდუქტი: სწრაფი მონტაჟი ----------

const REEL: { kind: "img" | "vid"; src: string; at?: number }[] = [
  { kind: "img", src: "ui/welcome.png" }, { kind: "vid", src: "rec/pen.mp4", at: 1 },
  { kind: "img", src: "ui/blocked.png" }, { kind: "vid", src: "rec/subscription.mp4", at: 2 },
  { kind: "img", src: "ui/paid_full.png" }, { kind: "vid", src: "rec/coffee.mp4", at: 3 },
  { kind: "img", src: "ui/landing.png" }, { kind: "img", src: "ui/done.png" },
];

const Reel: React.FC = () => (
  <AbsoluteFill style={{ background: K.bg }}>
    {REEL.map((r, i) => (
      <Sequence key={i} from={i * B} durationInFrames={B}>
        <AbsoluteFill style={{ padding: 60, alignItems: "center", justifyContent: "center" }}>
          {r.kind === "img" ? (
            <Img src={staticFile(r.src)} style={{ maxWidth: "100%", maxHeight: "100%", objectFit: "contain", borderRadius: 20 }} />
          ) : (
            <OffthreadVideo src={staticFile(r.src)} trimBefore={Math.round((r.at ?? 0) * 30)} muted
              style={{ width: "100%", height: "100%", objectFit: "contain", borderRadius: 20 }} />
          )}
        </AbsoluteFill>
        <Flash color={K.text} />
      </Sequence>
    ))}
    <AbsoluteFill style={{ alignItems: "flex-start", justifyContent: "flex-end", padding: 70, pointerEvents: "none" }}>
      <div style={{ fontFamily: MONO, fontSize: 34, fontWeight: 800, padding: "12px 24px", borderRadius: 10, background: K.bg, color: K.green }}>
        ● ნამდვილი სისტემა · სატესტო მონაცემები
      </div>
    </AbsoluteFill>
  </AbsoluteFill>
);

// ---------- 9. ბოლო ----------

const Outro: React.FC = () => {
  const f = useCurrentFrame();
  return (
    <Stage tint={K.green}>
      <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", textAlign: "center" }}>
        <Glitch size={190} font={MONO}>AGENT_GUARD</Glitch>
        <div style={{ fontSize: 64, fontWeight: 800, marginTop: 40, opacity: ap(f, 10, 10) }}>
          შენ ადგენ პირობებს. <span style={{ color: K.green }}>აგენტი მათ ფარგლებში მოქმედებს.</span>
        </div>
        <div style={{ fontFamily: MONO, fontSize: 30, color: K.dim, marginTop: 70, letterSpacing: "0.1em", opacity: ap(f, 24, 10) }}>
          GAIA NATIONAL AI HACKATHON 2026 · ლიზი · ოთო · ანრი
        </div>
      </AbsoluteFill>
    </Stage>
  );
};

// ---------- კომპოზიცია ----------

const PARTS: { el: React.ReactNode; beats: number; name: string }[] = [
  { el: <Open />, beats: 4, name: "Open" },
  { el: <Question />, beats: 6, name: "Question" },
  { el: <Attack />, beats: 10, name: "Attack" },
  { el: <Stop />, beats: 2, name: "Stop" },
  { el: <Logo />, beats: 6, name: "Logo" },
  ...FEATS.map((ft) => ({ el: <Feature ft={ft} />, beats: 8, name: ft.word })),
  { el: <Result />, beats: 10, name: "Result" },
  { el: <Reel />, beats: REEL.length, name: "Reel" },
  { el: <Outro />, beats: 10, name: "Outro" },
];
export const PROMO2_FRAMES = PARTS.reduce((a, p) => a + p.beats * B, 0);

export const Promo2: React.FC = () => {
  let at = 0;
  return (
    <AbsoluteFill style={{ background: K.bg }}>
      {PARTS.map((p) => {
        const from = at;
        at += p.beats * B;
        return <Sequence key={p.name} from={from} durationInFrames={p.beats * B} name={p.name}>{p.el}</Sequence>;
      })}
      {MUSIC ? <Audio src={staticFile(MUSIC)} /> : null}
    </AbsoluteFill>
  );
};
