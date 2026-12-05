// ჰაკათონის ვიდეო: სათაური → 01 პრობლემა → 02 გადაწყვეტა (+ ნამდვილი UI) → 03 შედეგი → 04 ტექნოლოგიები → დასასრული.
import React from "react";
import { AbsoluteFill } from "remotion";
import { TransitionSeries, linearTiming } from "@remotion/transitions";
import { fade } from "@remotion/transitions/fade";
import { PROBLEM_FRAMES, S1Problem } from "./S1Problem";
import { FIX_FRAMES, S2Fix } from "./S2Fix";
import { REAL_FRAMES, RESULT_FRAMES, S3Result, SReal } from "./S3Result";
import { END_FRAMES, S4Tech, SEnd, STitle, TECH_FRAMES, TITLE_FRAMES } from "./S4Tech";

const T = 12;
const fadeT = <TransitionSeries.Transition presentation={fade()} timing={linearTiming({ durationInFrames: T })} />;

export const HACK_FRAMES = TITLE_FRAMES + PROBLEM_FRAMES + FIX_FRAMES + REAL_FRAMES + RESULT_FRAMES + TECH_FRAMES + END_FRAMES - 6 * T;

export const HackVideo: React.FC = () => (
  <AbsoluteFill style={{ background: "#07080A" }}>
    <TransitionSeries>
      <TransitionSeries.Sequence name="Title" durationInFrames={150}><STitle /></TransitionSeries.Sequence>
      {fadeT}
      <TransitionSeries.Sequence name="01 Problem" durationInFrames={900}><S1Problem /></TransitionSeries.Sequence>
      {fadeT}
      <TransitionSeries.Sequence name="02 Fix" durationInFrames={1260}><S2Fix /></TransitionSeries.Sequence>
      {fadeT}
      <TransitionSeries.Sequence name="02 Real UI" durationInFrames={270}><SReal /></TransitionSeries.Sequence>
      {fadeT}
      <TransitionSeries.Sequence name="03 Result" durationInFrames={480}><S3Result /></TransitionSeries.Sequence>
      {fadeT}
      <TransitionSeries.Sequence name="04 Tech" durationInFrames={420}><S4Tech /></TransitionSeries.Sequence>
      {fadeT}
      <TransitionSeries.Sequence name="End" durationInFrames={180}><SEnd /></TransitionSeries.Sequence>
    </TransitionSeries>
  </AbsoluteFill>
);
