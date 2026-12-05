import React from "react";
import { AbsoluteFill, interpolate, random, useCurrentFrame, useVideoConfig } from "remotion";
import { TransitionSeries, springTiming } from "@remotion/transitions";
import { fade } from "@remotion/transitions/fade";
import { none } from "@remotion/transitions/none";
import { pushCut } from "@remotion/transitions/push-cut";
import { slide } from "@remotion/transitions/slide";
import { wipe } from "@remotion/transitions/wipe";
import {
  Blur, Chapter, Float, Glitch, Notice, Phone, Scene, Strike, TimeCtx, Wordmark, clamp, ease, s, useF, useP,
} from "./kit";
import { SHOP_SCENE_FRAMES, ShopStory } from "./Story";
import { C } from "./theme";

// სცენების ხანგრძლივობა წამებში
const SCENES = {
  intro: 3.6, shopBad: SHOP_SCENE_FRAMES / 30, smsBad: 4.6, problem: 7.4, rewind: 2.6, brand: 3.4,
  shopGood: SHOP_SCENE_FRAMES / 30, smsGood: 5.2, real: 6, proof: 4.6, end: 6,
};
const T = 16; // გადასვლის სიგრძე კადრებში

// ---------- I. პრობლემა ----------

export const Intro: React.FC = () => (
  <Scene dark>
    <AbsoluteFill style={{ justifyContent: "center", padding: "0 180px" }}>
      <Blur at={4} style={{ fontSize: 44, color: "#9AA0A8", fontWeight: 600 }}>2026.</Blur>
      <Blur at={16} dur={24} style={{ fontSize: 108, fontWeight: 800, letterSpacing: "-0.04em", lineHeight: 1.1, marginTop: 20 }}>
        AI აგენტები უკვე<br />ჩვენ მაგივრად ყიდულობენ.
      </Blur>
    </AbsoluteFill>
  </Scene>
);

export const SmsBad: React.FC = () => (
  <Scene dark>
    <AbsoluteFill style={{ flexDirection: "row", alignItems: "center", padding: "0 160px", gap: 140 }}>
      <div style={{ flex: 1 }}>
        <Blur at={34} style={{ fontSize: 46, color: "#9AA0A8" }}>ბიუჯეტი იყო <Strike at={60} color="#9AA0A8">250₾</Strike></Blur>
        <Blur at={50} style={{ fontSize: 132, fontWeight: 800, letterSpacing: "-0.045em", lineHeight: 1.05, marginTop: 20 }}>
          გადახდილია<br /><span style={{ color: "#FF5A5A" }}><Glitch strength={0.6} seed="589">589₾.</Glitch></span>
        </Blur>
      </div>
      <Phone at={0} tone="bad">
        <Notice at={14} tone="bad" title="TBC Bank" body={<>ბარათიდან ჩამოიჭრა <b>589.00₾</b><br />„პრემიუმ არქტიკა“ · უცნობი მაღაზია</>} />
      </Phone>
    </AbsoluteFill>
  </Scene>
);

const PROBLEMS: React.ReactNode[] = [
  <>აგენტს <u>შენი ბარათი</u> აქვს.</>,
  <>მის მოტყუებას <span style={{ color: "#FF5A5A" }}>ერთი წინადადება</span> ჰყოფნის.</>,
  <>ბანკმა არ იცის, <span style={{ color: "#9AA0A8" }}>რა დაავალე აგენტს.</span></>,
];

export const Problem: React.FC = () => {
  const f = useF();
  const per = s(2.3);
  const i = Math.min(PROBLEMS.length - 1, Math.floor(f / per));
  const local = f - i * per;
  const last = i === PROBLEMS.length - 1;
  return (
    <Scene dark zoom={0.06}>
      <AbsoluteFill style={{ justifyContent: "center", padding: "0 180px" }}>
        <Chapter n="!" label="პრობლემა" dark />
        <div style={{ display: "flex", gap: 14, marginTop: 40 }}>
          {PROBLEMS.map((_, k) => (
            <div key={k} style={{ height: 8, width: k === i ? 120 : 50, borderRadius: 4, background: k <= i ? "#fff" : "#3A3D44" }} />
          ))}
        </div>
        <div style={{ fontSize: 104, fontWeight: 800, letterSpacing: "-0.04em", lineHeight: 1.12, marginTop: 50,
          opacity: interpolate(local, [0, 10, per - 8, per], [0, 1, 1, last ? 1 : 0], clamp),
          filter: `blur(${interpolate(local, [0, 10], [16, 0], clamp)}px)`,
          transform: `translateY(${interpolate(local, [0, 12], [30, 0], { ...clamp, easing: ease })}px)` }}>
          <Glitch strength={local < 8 ? 1 : 0} seed={`p${i}`}>{PROBLEMS[i]}</Glitch>
        </div>
      </AbsoluteFill>
    </Scene>
  );
};

/** უკან გადახვევა: იგივე მაღაზიის სცენა უკუღმა, VHS ხაზებით. */
export const Rewind: React.FC = () => {
  const f = useCurrentFrame();
  const { durationInFrames: d } = useVideoConfig();
  const back = Math.round(interpolate(f, [0, d - 10], [SHOP_SCENE_FRAMES - 1, 0], { ...clamp, easing: ease }));
  const jitter = (random(`rw-${f}`) - 0.5) * 16;
  return (
    <AbsoluteFill style={{ background: "#000" }}>
      <AbsoluteFill style={{ filter: "saturate(0.3) contrast(1.15) brightness(0.8)", transform: `translateX(${jitter}px)` }}>
        <TimeCtx.Provider value={back}><ShopStory guarded={false} /></TimeCtx.Provider>
      </AbsoluteFill>
      <AbsoluteFill style={{ background: "repeating-linear-gradient(0deg, rgba(0,0,0,.25) 0 2px, transparent 2px 5px)" }} />
      <div style={{ position: "absolute", left: 0, right: 0, top: `${(f * 37) % 100}%`, height: 40,
        background: "rgba(255,255,255,.12)", filter: "blur(6px)" }} />
      <AbsoluteFill style={{ alignItems: "center", justifyContent: "center" }}>
        <div style={{ background: "rgba(0,0,0,.78)", color: "#fff", borderRadius: 28, padding: "26px 46px", fontSize: 66,
          fontWeight: 800, letterSpacing: "-0.03em", display: "flex", gap: 26, alignItems: "center",
          fontFamily: '"Noto Sans Georgian Variable", sans-serif' }}>
          <span style={{ fontSize: 60 }}>⏪</span> თავიდან. ოღონდ დაცულად.
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

// ---------- II. გადაწყვეტა ----------

export const Brand: React.FC = () => (
  <Scene>
    <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", textAlign: "center" }}>
      <Wordmark at={2} size={290} />
      <Blur at={s(1.3)} style={{ fontSize: 46, color: C.ink2, marginTop: 40 }}>
        აგენტი ყიდულობს. <b style={{ color: C.ink }}>შენ</b> აკონტროლებ.
      </Blur>
    </AbsoluteFill>
  </Scene>
);

export const SmsGood: React.FC = () => (
  <Scene dark>
    <AbsoluteFill style={{ flexDirection: "row", alignItems: "center", padding: "0 160px", gap: 140 }}>
      <div style={{ flex: 1 }}>
        <Blur at={40} style={{ fontSize: 46, color: "#9AA0A8" }}>ბიუჯეტი 250₾. გადახდილია</Blur>
        <Blur at={56} style={{ fontSize: 150, fontWeight: 800, letterSpacing: "-0.045em", lineHeight: 1.05, marginTop: 10, color: "#34D399" }}>
          239₾.
        </Blur>
        <Blur at={80} style={{ fontSize: 50, fontWeight: 700, marginTop: 26 }}>ზუსტად ის, რაც დაავალე.</Blur>
      </div>
      <Phone at={0} tone="ok">
        <Notice at={12} tone="info" title="TBC Bank" body={<>დაიბლოკა <b>300₾</b> · მანდატის ლიმიტი</>} />
        <Notice at={46} tone="ok" title="TBC Bank" body={<>ჩამოიჭრა <b>239.00₾</b> · „ლაგოდეხი“<br />61₾ ბარათზე თავისუფლდება</>} />
      </Phone>
    </AbsoluteFill>
  </Scene>
);

export const Real: React.FC = () => (
  <Scene dark>
    <AbsoluteFill style={{ padding: "110px 160px 0" }}>
      <Chapter n="✓" label="ეს რეალური სისტემაა, არა სლაიდი" dark />
      <Blur at={10} style={{ fontSize: 84, fontWeight: 800, letterSpacing: "-0.035em", marginTop: 26 }}>
        მანდატი. Firewall. TBC.
      </Blur>
    </AbsoluteFill>
    <Float src="ui/blocked.png" width={560} at={18} rot={-4} style={{ left: 150, top: 430 }} />
    <Float src="ui/ask.png" width={520} at={30} rot={1} style={{ left: 700, top: 360 }} />
    <Float src="ui/done.png" width={540} at={42} rot={4} style={{ left: 1230, top: 420 }} />
  </Scene>
);

const Count: React.FC<{ to: number; at: number }> = ({ to, at }) => {
  const f = useF();
  return <>{Math.round(interpolate(f, [at, at + 30], [0, to], { ...clamp, easing: ease }))}</>;
};

const PROOF: { n: number; label: string }[] = [
  { n: 3, label: "ხელმოწერილი დოკუმენტი ყოველ ყიდვაზე" },
  { n: 0, label: "ბარათის მონაცემი აგენტთან" },
  { n: 342, label: "ავტომატური ტესტი" },
];

export const Proof: React.FC = () => (
  <Scene>
    <AbsoluteFill style={{ justifyContent: "center", padding: "0 160px" }}>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 80, width: "100%" }}>
        {PROOF.map((p, i) => (
          <Blur key={p.label} at={6 + i * 8}>
            <div style={{ fontSize: 280, fontWeight: 800, letterSpacing: "-0.05em", lineHeight: 1, fontVariantNumeric: "tabular-nums" }}>
              <Count to={p.n} at={6 + i * 8} />
            </div>
            <div style={{ height: 3, background: C.ink, width: 80, margin: "30px 0 22px" }} />
            <div style={{ fontSize: 40, color: C.ink2, lineHeight: 1.35, maxWidth: 440 }}>{p.label}</div>
          </Blur>
        ))}
      </div>
    </AbsoluteFill>
  </Scene>
);

export const End: React.FC = () => {
  const line = useP(s(2.2), 20);
  return (
    <Scene>
      <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", textAlign: "center" }}>
        <Wordmark at={2} size={250} />
        <Blur at={s(1.1)} style={{ fontSize: 56, fontWeight: 700, marginTop: 36 }}>შენი ფული. შენი წესები.</Blur>
        <div style={{ marginTop: 44, fontSize: 32, color: C.ink2, opacity: line, filter: `blur(${(1 - line) * 10}px)` }}>
          აგენტური გადახდების დაცვის ფენა ქართული ბანკებისა და მაღაზიებისთვის
        </div>
        <Blur at={s(3)} style={{ position: "absolute", bottom: 80, fontSize: 18, letterSpacing: "0.3em", color: C.mute, fontWeight: 600 }}>
          GAIA NATIONAL AI HACKATHON 2026 · AGENTIC PAYMENTS · TBC
        </Blur>
      </AbsoluteFill>
    </Scene>
  );
};

// ---------- კომპოზიცია ----------

const ShopBad: React.FC = () => <ShopStory guarded={false} />;
const ShopGood: React.FC = () => <ShopStory guarded />;

type Key = keyof typeof SCENES;
const timing = springTiming({ config: { damping: 200 }, durationInFrames: T });
const cut = springTiming({ config: { damping: 200 }, durationInFrames: 2 });

// სცენა და მისი გადასვლა შემდეგზე (null = ბოლო)
type Tr = { el: React.ReactElement; frames: number };
const tr = (presentation: Parameters<typeof TransitionSeries.Transition>[0]["presentation"], t = timing): Tr => ({
  el: <TransitionSeries.Transition presentation={presentation} timing={t} />,
  frames: t.getDurationInFrames({ fps: 30 }),
});

const ORDER: [Key, React.FC, Tr | null][] = [
  ["intro", Intro, tr(fade())],
  ["shopBad", ShopBad, tr(pushCut({ flashColor: "#DC2626", flashOpacity: 0.8 }))],
  ["smsBad", SmsBad, tr(fade())],
  ["problem", Problem, tr(none(), cut)],
  ["rewind", Rewind, tr(pushCut({ flashColor: "#fff", flashOpacity: 1 }))],
  ["brand", Brand, tr(slide({ direction: "from-right" }))],
  ["shopGood", ShopGood, tr(wipe({ direction: "from-left" }))],
  ["smsGood", SmsGood, tr(slide({ direction: "from-bottom" }))],
  ["real", Real, tr(wipe({ direction: "from-right" }))],
  ["proof", Proof, tr(fade())],
  ["end", End, null],
];

const dur = (k: Key) => Math.round(SCENES[k] * 30);
export const PROMO_FRAMES = ORDER.reduce((a, [k, , t]) => a + dur(k) - (t ? t.frames : 0), 0);

export const Promo: React.FC = () => (
  <AbsoluteFill style={{ background: "#08090B" }}>
    <TransitionSeries>
      {ORDER.flatMap(([key, Comp, t]) => [
        <TransitionSeries.Sequence key={key} durationInFrames={dur(key)} name={key}><Comp /></TransitionSeries.Sequence>,
        ...(t ? [React.cloneElement(t.el, { key: `${key}-t` })] : []),
      ])}
    </TransitionSeries>
  </AbsoluteFill>
);
