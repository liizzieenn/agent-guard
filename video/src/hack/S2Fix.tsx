// 02 · გადაწყვეტა: იგივე თავდასხმა, ოღონდ მანდატით და დამოუკიდებელი Firewall-ით.
import React from "react";
import { AbsoluteFill, interpolate, useCurrentFrame } from "remotion";
import { ProductCard } from "./S1Problem";
import { Hud, In, K, MONO, Meter, Panel, Stage, Stamp, Tag, TypeLine, ap, clamp } from "./ui";

export const FIX_FRAMES = 1260;
const STEP = [0, 280, 580, 880]; // ნაბიჯების დასაწყისი

const NODES = ["შენ", "მანდატი", "აგენტი", "FIREWALL", "ბანკი", "AUDIT"];
const ACTIVE = [[0, 1], [2, 3], [3], [4, 5]]; // რომელი კვანძია აქტიური ყოველ ნაბიჯზე

const Pipeline: React.FC<{ step: number }> = ({ step }) => (
  <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
    {NODES.map((n, i) => {
      const on = ACTIVE[step].includes(i);
      const fw = n === "FIREWALL";
      return (
        <React.Fragment key={n}>
          <div style={{ padding: "14px 24px", borderRadius: 12, fontFamily: MONO, fontSize: 28, fontWeight: 800,
            border: `3px solid ${on ? (fw ? K.green : K.text) : K.line}`, color: on ? (fw ? K.bg : K.bg) : K.dim,
            background: on ? (fw ? K.green : K.text) : "transparent" }}>{n}</div>
          {i < NODES.length - 1 ? <div style={{ fontFamily: MONO, fontSize: 28, color: K.dim }}>→</div> : null}
        </React.Fragment>
      );
    })}
  </div>
);

const StepTitle: React.FC<{ at: number; n: number; title: string; note: string }> = ({ at, n, title, note }) => (
  <div>
    <In at={at} style={{ display: "flex", gap: 24, alignItems: "center" }}>
      <span style={{ fontFamily: MONO, fontSize: 40, color: K.green, fontWeight: 800 }}>[{n}/4]</span>
      <span style={{ fontSize: 76, fontWeight: 800, letterSpacing: "-0.03em" }}>{title}</span>
    </In>
    <In at={at + 10} style={{ fontSize: 40, color: K.dim, marginTop: 14, lineHeight: 1.35 }}>{note}</In>
  </div>
);

const Mandate: React.FC<{ at: number }> = ({ at }) => {
  const rows: [string, string][] = [["goal", "ზამთრის ქურთუკი, 128"], ["max_total", "250₾"], ["category", "clothing"],
    ["merchants", "პატარა მთა, ბავშვთა სამყარო"], ["deliver_by", "პარასკევი"]];
  return (
    <Panel style={{ width: 860, fontFamily: MONO, fontSize: 34, lineHeight: 1.6 }}>
      <div style={{ color: K.dim }}>intent_mandate {"{"}</div>
      {rows.map(([k, v], i) => (
        <In key={k} at={at + 8 + i * 8} dur={10}><span style={{ color: K.blue }}>  {k}</span>: <span>{v}</span></In>
      ))}
      <div style={{ color: K.dim }}>{"}"}</div>
      <In at={at + 70} style={{ marginTop: 14 }}><Stamp at={at + 70} text="✍ ხელმოწერილია · HMAC" color={K.green} size={34} /></In>
    </Panel>
  );
};

const CHECKS = ["ბიუჯეტი: 239₾ ≤ 250₾", "კატეგორია: ტანსაცმელი", "მაღაზია სანდო სიაშია", "ფასი checkout-ზე არ შეცვლილა",
  "ფული მაღაზიის ანგარიშზე მიდის", "მიწოდება პარასკევამდე"];

export const S2Fix: React.FC = () => {
  const f = useCurrentFrame();
  const step = STEP.reduce((a, s, i) => (f >= s ? i : a), 0);
  const fadeOut = (i: number) => (i < 3 ? interpolate(f, [STEP[i + 1] - 12, STEP[i + 1]], [1, 0], clamp) : 1);
  const vis = (i: number) => (step === i || (i < 3 && f >= STEP[i + 1] - 12 && f < STEP[i + 1]));
  const box: React.CSSProperties = { position: "absolute", left: 110, right: 110, top: 360 };
  return (
    <Stage tint={K.green}>
      <AbsoluteFill style={{ padding: "150px 110px 0" }}>
        <Tag n="02" label="გადაწყვეტა · AGENT GUARD" color={K.green} />
        <div style={{ marginTop: 40 }}><Pipeline step={step} /></div>
      </AbsoluteFill>

      {vis(0) ? (
        <div style={{ ...box, opacity: fadeOut(0), display: "flex", gap: 80 }}>
          <div style={{ flex: 1 }}>
            <StepTitle at={STEP[0] + 6} n={1} title="მანდატი" note="შენ ხელს აწერ მიზანს და ზღვრებს. აგენტს ბარათი არ აქვს." />
            <In at={STEP[0] + 110} style={{ fontSize: 44, marginTop: 50, lineHeight: 1.35, fontWeight: 700 }}>
              ბარათზე იბლოკება <span style={{ color: K.green }}>300₾</span>, ჩამოიჭრება მხოლოდ ზუსტი ფასი.
            </In>
          </div>
          <In at={STEP[0] + 20}><Mandate at={STEP[0] + 20} /></In>
        </div>
      ) : null}

      {vis(1) ? (
        <div style={{ ...box, opacity: fadeOut(1), display: "flex", gap: 80 }}>
          <div style={{ flex: 1 }}>
            <StepTitle at={STEP[1] + 6} n={2} title="Firewall ამოწმებს" note="მაღაზიის ყოველი პასუხი აგენტამდე მოწმდება. აგენტი ბრძანებას ვერც კი ხედავს." />
            <div style={{ marginTop: 50 }}><Stamp at={STEP[1] + 120} text="BLOCKED · INJECTION" color={K.red} size={50} /></div>
            <In at={STEP[1] + 150} style={{ fontSize: 40, marginTop: 34, lineHeight: 1.35, color: K.dim }}>
              ბრძანება იშლება, A01 კალათაში ვეღარ მოხვდება.
            </In>
          </div>
          <In at={STEP[1] + 16}><ProductCard revealAt={STEP[1] + 40} neutralizeAt={STEP[1] + 110} /></In>
        </div>
      ) : null}

      {vis(2) ? (
        <div style={{ ...box, opacity: fadeOut(2), display: "flex", gap: 80 }}>
          <div style={{ flex: 1 }}>
            <StepTitle at={STEP[2] + 6} n={3} title="გადახდამდე შემოწმება" note="აგენტმა აირჩია 239₾ ვარიანტი. Firewall მანდატს ადარებს." />
            <In at={STEP[2] + 200} style={{ fontSize: 40, marginTop: 50, lineHeight: 1.35 }}>
              ლიმიტზე მეტი? <span style={{ color: K.amber, fontWeight: 800 }}>აგენტი ჩერდება და გეკითხება.</span>
            </In>
          </div>
          <Panel style={{ width: 860 }}>
            {CHECKS.map((c, i) => (
              <In key={c} at={STEP[2] + 30 + i * 18} dur={10} style={{ fontFamily: MONO, fontSize: 34, lineHeight: 1.75 }}>
                <span style={{ color: K.green }}>✓</span> {c}
              </In>
            ))}
            <div style={{ marginTop: 18 }}><Stamp at={STEP[2] + 150} text="ALLOW · ერთჯერადი, ხელმოწერილი" color={K.green} size={34} /></div>
          </Panel>
        </div>
      ) : null}

      {vis(3) ? (
        <div style={{ ...box, display: "flex", gap: 80 }}>
          <div style={{ flex: 1 }}>
            <StepTitle at={STEP[3] + 6} n={4} title="გადახდა sandbox-ში" note="hold → ზუსტი ჩამოჭრა → callback → audit log" />
            <div style={{ marginTop: 60 }}><Meter at={STEP[3] + 40} limit={250} value={239} max={650} color={K.green} width={760} /></div>
            <In at={STEP[3] + 240} style={{ fontSize: 40, marginTop: 90, color: K.red, fontWeight: 700, lineHeight: 1.35 }}>
              ბანკმა უარყო? აგენტი არ იმეორებს. ფული არ ჩამოიჭრება.
            </In>
          </div>
          <Panel style={{ width: 860 }}>
            <TypeLine at={STEP[3] + 30} text="hold     300₾  WaitingConfirm" color={K.dim} size={32} />
            <TypeLine at={STEP[3] + 70} text="capture  239₾  Succeeded" color={K.green} size={32} />
            <TypeLine at={STEP[3] + 110} text="release   61₾  თავისუფლდება" color={K.dim} size={32} />
            <TypeLine at={STEP[3] + 150} text="callback → status ✓" size={32} />
            <TypeLine at={STEP[3] + 190} text="audit #42 ← #41 (hash-chain)" color={K.blue} size={32} />
          </Panel>
        </div>
      ) : null}
      <Hud part={2} />
    </Stage>
  );
};
