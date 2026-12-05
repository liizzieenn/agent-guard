import { Composition } from "remotion";
import { Promo, PROMO_FRAMES } from "./Promo";
import { Submission, SUBMISSION_FRAMES } from "./Submission";
import { FPS } from "./theme";

export const Root: React.FC = () => (
  <>
    <Composition id="Submission" component={Submission} durationInFrames={SUBMISSION_FRAMES} fps={FPS} width={1920} height={1080} />
    <Composition id="Promo" component={Promo} durationInFrames={PROMO_FRAMES} fps={FPS} width={1920} height={1080} />
  </>
);
