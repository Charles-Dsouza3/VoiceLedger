// Keep the same path commands in each frame so the browser can interpolate
// the curved boundary and the smaller drops as they merge into the wave.
function inkFrame(x: number, y: number, reach: number, t: number) {
  const radius = reach * t;
  const unit = Math.min(innerWidth, innerHeight, 950);
  const ripple = Math.min(radius * 0.18, unit * 0.045) * (1 - t ** 5);
  const points = Array.from({ length: 144 }, (_, i) => {
    const a = (i * Math.PI) / 72;
    const r =
      radius +
      ripple *
        (0.54 * Math.sin(9 * a + 6 * t) +
          0.32 * Math.cos(19 * a - 8 * t) +
          0.23 * Math.sin(34 * a + 10 * t) +
          0.17 * Math.cos(51 * a - 5 * t));
    return [x + r * Math.cos(a), y + r * Math.sin(a)];
  });
  let path = "";
  points.forEach(([px, py], i) => {
    const [nx, ny] = points[(i + 1) % points.length];
    const mid = Math.round((px + nx) / 2) + " " + Math.round((py + ny) / 2);
    if (!i) path = "M" + mid;
    else path += "Q" + Math.round(px) + " " + Math.round(py) + " " + mid;
  });
  const [first, second] = points;
  path +=
    "Q" +
    first.map(Math.round).join(" ") +
    " " +
    first.map((v, i) => Math.round((v + second[i]) / 2)).join(" ") +
    "Z";
  for (let i = 0; i < 32; i++) {
    const a = i * 2.4;
    const distance = reach * (0.09 + ((i * 13) % 32) / 36);
    const life = Math.max(
      0,
      1 - Math.abs(radius - distance + unit * 0.045) / (unit * 0.16),
    );
    const size = Math.round(
      unit * (0.009 + (i % 5) * 0.004) * life * Math.min(1, t * 20),
    );
    const cx = Math.round(x + distance * Math.cos(a));
    const cy = Math.round(y + distance * Math.sin(a));
    // Cubic curves keep the same segment count even at zero radius.
    // A zero-length SVG arc may be dropped by the browser during interpolation.
    const k = size * 0.552285;
    path += `M${cx - size} ${cy}c0 ${-k} ${size - k} ${-size} ${size} ${-size}c${k} 0 ${size} ${size - k} ${size} ${size}c0 ${k} ${k - size} ${size} ${-size} ${size}c${-k} 0 ${-size} ${k - size} ${-size} ${-size}Z`;
  }
  return 'path("' + path + '")';
}

// A narrow ink rim keeps the wave visible where two light surfaces meet.
// It lives in the incoming view, so its outer half follows the reveal clip.
function burgundyRim() {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("aria-hidden", "true");
  svg.style.cssText =
    "position:fixed;inset:0;width:100%;height:100%;pointer-events:none;z-index:2147483647";
  const rim = document.createElementNS(ns, "path");
  rim.setAttribute("fill", "none");
  rim.setAttribute("stroke", "var(--accent)");
  rim.setAttribute("stroke-linejoin", "round");
  rim.setAttribute("stroke-width", "10");
  svg.append(rim);
  document.body.append(svg);
  return rim;
}

// Chrome can still be compositing the last snapshot when another theme is
// selected. Release it before starting a new capture, keeping only the latest choice.
let active: ViewTransition | undefined;
let selection = 0;
export async function revealTheme(picker: HTMLElement, apply: () => void) {
  const id = ++selection;
  if (active) {
    const previous = active;
    // Do not interrupt a snapshot while it is being painted.
    await previous.finished.catch(() => {});
    await new Promise<void>((resolve) =>
      requestAnimationFrame(() => requestAnimationFrame(() => resolve())),
    );
    if (id !== selection) return;
  }
  if (
    !document.startViewTransition ||
    matchMedia("(prefers-reduced-motion: reduce)").matches
  ) {
    apply();
    return;
  }
  const rect = picker.getBoundingClientRect();
  const x = rect.left + rect.width / 2;
  const y = rect.top + rect.height / 2;
  const reach =
    Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y)) + 6;
  let rim: SVGPathElement | undefined;
  const transition = document.startViewTransition(() => {
    apply();
    if (
      document.documentElement.dataset.vlTheme === "Burgundy" &&
      CSS.supports("d", 'path("M0 0")')
    ) {
      rim = burgundyRim();
    }
  });
  active = transition;
  const cleanup = () => {
    rim?.ownerSVGElement?.remove();
    if (active === transition) active = undefined;
  };
  transition.finished.then(cleanup, cleanup);
  transition.ready
    .then(() => {
      if (id !== selection) return;
      const clipPath = Array.from({ length: 19 }, (_, i) =>
        inkFrame(x, y, reach, i / 18),
      );
      const timing = {
        duration: 920,
        easing: "cubic-bezier(.32,.06,.28,1)",
        fill: "both",
      } as const;
      rim?.animate({ d: clipPath, opacity: [0.86, 0.7, 0.55, 0] }, timing);
      document.documentElement.animate(
        { clipPath },
        {
          ...timing,
          pseudoElement: "::view-transition-new(root)",
        },
      );
    })
    .catch(() => transition.skipTransition());
}
