import { Composition, Folder } from "remotion";
import { Promo, PROMO_FRAMES } from "./Promo";
import { Submission, SUBMISSION_FRAMES } from "./Submission";
import { HackVideo, HACK_FRAMES } from "./hack/HackVideo";
import { PROBLEM_FRAMES, S1Problem } from "./hack/S1Problem";
import { FIX_FRAMES, S2Fix } from "./hack/S2Fix";
import { REAL_FRAMES, RESULT_FRAMES, S3Result, SReal } from "./hack/S3Result";
import { END_FRAMES, S4Tech, SEnd, STitle, TECH_FRAMES, TITLE_FRAMES } from "./hack/S4Tech";
import { Demo2, DEMO2_FRAMES } from "./demo2/Demo2";
import { Promo2, PROMO2_FRAMES } from "./promo2/Promo2";
import { Promo3, PROMO3_FRAMES } from "./promo3/Promo3";
import { SubPromo, SUB_FRAMES } from "./sub/SubPromo";
import { FinalPromo, FINAL_FRAMES, FinalVoiced, VOICED_FRAMES } from "./sub/FinalPromo";
import { FPS } from "./theme";

const size = { fps: FPS, width: 1920, height: 1080 };

export const Root: React.FC = () => (
  <>
    <Composition id="FinalVoiced" component={FinalVoiced} durationInFrames={VOICED_FRAMES} {...size} />
    <Composition id="FinalPromo" component={FinalPromo} durationInFrames={FINAL_FRAMES} {...size} />
    <Composition id="SubmissionPromo" component={SubPromo} durationInFrames={SUB_FRAMES} {...size} />
    <Composition id="ChillPromo" component={Promo3} durationInFrames={PROMO3_FRAMES} {...size} />
    <Composition id="HackPromo" component={Promo2} durationInFrames={PROMO2_FRAMES} {...size} />
    <Composition id="Demo2Min" component={Demo2} durationInFrames={DEMO2_FRAMES} {...size} />
    <Composition id="Hackathon" component={HackVideo} durationInFrames={HACK_FRAMES} {...size} />
    <Folder name="Hackathon-Scenes">
      <Composition id="H-Title" component={STitle} durationInFrames={TITLE_FRAMES} {...size} />
      <Composition id="H-Problem" component={S1Problem} durationInFrames={PROBLEM_FRAMES} {...size} />
      <Composition id="H-Fix" component={S2Fix} durationInFrames={FIX_FRAMES} {...size} />
      <Composition id="H-RealUI" component={SReal} durationInFrames={REAL_FRAMES} {...size} />
      <Composition id="H-Result" component={S3Result} durationInFrames={RESULT_FRAMES} {...size} />
      <Composition id="H-Tech" component={S4Tech} durationInFrames={TECH_FRAMES} {...size} />
      <Composition id="H-End" component={SEnd} durationInFrames={END_FRAMES} {...size} />
    </Folder>
    <Composition id="Submission" component={Submission} durationInFrames={SUBMISSION_FRAMES} {...size} />
    <Composition id="Promo" component={Promo} durationInFrames={PROMO_FRAMES} {...size} />
  </>
);
