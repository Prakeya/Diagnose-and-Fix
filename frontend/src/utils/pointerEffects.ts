/**
 * Global pointer micro-interactions adapted from Render72:
 *  - .fx-fill   captures entry coordinates (--fx, --fy) for radial hover fill
 *  - .fx-magnet gently pulls primary CTA buttons toward the cursor
 *
 * Uses event delegation once on document; disabled on touch and reduced-motion.
 */

const MAGNET_PULL = 0.22;
const MAGNET_MAX_PX = 8;

const canUseEffects = (): boolean => {
  try {
    const finePointer = window.matchMedia("(hover: hover) and (pointer: fine)").matches;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    return finePointer && !reduced;
  } catch {
    return false;
  }
};

const clamp = (value: number, limit: number): number => {
  if (value > limit) return limit;
  if (value < -limit) return -limit;
  return value;
};

let installed = false;
let magnetFrame = 0;
let magnetTarget: HTMLElement | null = null;
let magnetX = 0;
let magnetY = 0;

const applyMagnet = () => {
  magnetFrame = 0;
  if (!magnetTarget) return;
  magnetTarget.style.transform = `translate(${magnetX.toFixed(1)}px, ${magnetY.toFixed(1)}px)`;
};

const releaseMagnet = (element: HTMLElement | null) => {
  if (element) {
    element.style.transform = "";
  }
};

const onPointerOver = (event: PointerEvent) => {
  if (event.pointerType !== "mouse" || !(event.target instanceof Element)) return;
  const fill = event.target.closest(".fx-fill") as HTMLElement | null;
  if (!fill) return;
  if (event.relatedTarget instanceof Node && fill.contains(event.relatedTarget)) return;

  const rect = fill.getBoundingClientRect();
  fill.style.setProperty("--fx", `${event.clientX - rect.left}px`);
  fill.style.setProperty("--fy", `${event.clientY - rect.top}px`);
};

const onPointerMove = (event: PointerEvent) => {
  if (event.pointerType !== "mouse" || !(event.target instanceof Element)) return;
  const magnet = event.target.closest(".fx-magnet") as HTMLElement | null;
  if (magnet !== magnetTarget) {
    releaseMagnet(magnetTarget);
    magnetTarget = magnet;
  }
  if (!magnet) return;

  const rect = magnet.getBoundingClientRect();
  magnetX = clamp((event.clientX - (rect.left + rect.width / 2)) * MAGNET_PULL, MAGNET_MAX_PX);
  magnetY = clamp((event.clientY - (rect.top + rect.height / 2)) * MAGNET_PULL, MAGNET_MAX_PX);
  if (!magnetFrame) {
    magnetFrame = requestAnimationFrame(applyMagnet);
  }
};

const onPointerLeaveWindow = () => {
  releaseMagnet(magnetTarget);
  magnetTarget = null;
};

export const installPointerEffects = (): void => {
  if (installed || typeof window === "undefined" || !canUseEffects()) return;
  installed = true;
  document.addEventListener("pointerover", onPointerOver, { passive: true });
  document.addEventListener("pointermove", onPointerMove, { passive: true });
  document.documentElement.addEventListener("pointerleave", onPointerLeaveWindow);
};
