import "@fontsource-variable/noto-sans-georgian/standard.css";

// მონოქრომული პალიტრა + მცირე აქცენტები (იგივე, რაც landing/-ში და UI-ში)
export const C = {
  ink: "#0B0C0F", ink2: "#3A3F48", mute: "#8A9099", line: "#E4E6EA",
  green: "#059669", red: "#DC2626", amber: "#F59E0B",
};
// wdth ღერძი: 62.5 = ვიწრო (ლოგოსთვის), 100 = ჩვეულებრივი
export const FONT = `"Noto Sans Georgian Variable", "Noto Sans Georgian", system-ui, sans-serif`;
export const FPS = 30;
export const s = (sec: number) => Math.round(sec * FPS);
