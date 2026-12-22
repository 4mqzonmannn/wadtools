// ManiaMapAnalyser's dan estimate, "Reform 4 high || LN 5 mid"; empty for keys it has no dans for.
//
// Not part of the program: the estimate rests on Star-Rating-Rebirth, which comes without a
// licence, so it cannot be passed on. bundle.py --dan adds it from your own ManiaMapAnalyser.
import { runSunnyEstimatorFromText } from "mma/js/estimator/sunnyEstimator.js";

globalThis.dan = function (text, rate) {
    let label = "";
    try { label = String(runSunnyEstimatorFromText(text, { speedRate: Number(rate) }).estDiff || ""); } catch (error) { /* none */ }
    return JSON.stringify(/unknown|unsupported|invalid|nan/i.test(label) ? "" : label);
};
