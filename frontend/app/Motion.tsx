"use client";
import { useEffect, useRef, useState } from "react";
import { AudioLines } from "lucide-react";

export function Intro() {
  return (
    <div className="intro" aria-hidden>
      <div>
        <AudioLines />
        VoiceLedger
      </div>
    </div>
  );
}

export function Ribbons() {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const el = ref.current!,
      ctx = el.getContext("2d");
    if (!ctx) return;
    const reduced = matchMedia("(prefers-reduced-motion: reduce)");
    let frame = 0,
      last = 0,
      offset = 0;
    function draw(ms: number) {
      frame = requestAnimationFrame(draw);
      if (document.hidden || ms - last < 40) return;
      last = ms;
      const w = el.clientWidth,
        h = el.clientHeight;
      if (!w || !h) return;
      const scale = Math.min(1.5, devicePixelRatio);
      if (
        el.width !== Math.round(w * scale) ||
        el.height !== Math.round(h * scale)
      ) {
        el.width = Math.round(w * scale);
        el.height = Math.round(h * scale);
      }
      ctx!.setTransform(scale, 0, 0, scale, 0, 0);
      ctx!.clearRect(0, 0, w, h);
      const t = reduced.matches ? 0 : ms / 1900;
      offset +=
        ((reduced.matches ? 0 : Math.min(1, scrollY / h)) - offset) * 0.08;
      ctx!.globalCompositeOperation = "lighter";
      const start = w * (0.27 + 0.39 * offset),
        sy = h * (0.66 - 0.4 * offset);
      const g = ctx!.createLinearGradient(0, 0, w, 0);
      g.addColorStop(0, "#e5551300");
      g.addColorStop(0.25, "#ffb354");
      g.addColorStop(0.63, "#e3784c");
      g.addColorStop(1, "#f7ca7600");
      ctx!.strokeStyle = g;
      for (let j = 0; j < 64; j++) {
        const a = j / 64,
          b = Math.sin(a * 6.28 + t);
        ctx!.globalAlpha = 0.055 + 0.06 * (1 + b);
        ctx!.lineWidth = j % 7 === 0 ? 3 : 0.65;
        ctx!.beginPath();
        ctx!.moveTo(-10, h * (0.85 + 0.1 * b));
        ctx!.bezierCurveTo(
          w * 0.22,
          h * (0.8 + 0.3 * b),
          start - w * 0.2,
          sy + 0.1 * h * b,
          start,
          sy,
        );
        ctx!.bezierCurveTo(
          start + w * 0.2,
          sy - 0.37 * h * b,
          w * 0.78,
          h * (a + 0.18 * Math.sin(t + a * 6)),
          w + 10,
          h * (0.33 + 0.55 * b),
        );
        ctx!.stroke();
      }
    }
    frame = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(frame);
  }, []);
  return <canvas className="ribbons" ref={ref} aria-hidden />;
}

function Count({ value }: { value: number }) {
  const [n, set] = useState(0);
  useEffect(() => {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) {
      set(value);
      return;
    }
    const start = performance.now();
    let id = 0;
    function tick(now: number) {
      const p = Math.max(0, Math.min(1, (now - start) / 820));
      set(Math.round(value * (1 - (1 - p) ** 3)));
      if (p < 1) id = requestAnimationFrame(tick);
    }
    id = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(id);
  }, [value]);
  return <b>{n.toLocaleString("en-IN")}</b>;
}

export function Pulse({
  values,
  onOpen,
}: {
  values: number[];
  onOpen: (i: number) => void;
}) {
  return (
    <div className="pulse">
      {["Drafts to review", "Products", "Open tasks"].map((label, i) => (
        <button key={label} onClick={() => onOpen(i + 1)}>
          <span>{label}</span>
          <Count value={values[i]} />
          <svg viewBox="0 0 88 40" aria-hidden>
            {Array.from({ length: 13 }, (_, j) => (
              <rect
                key={j}
                x={j * 7}
                y={40 - (6 + 29 * Math.sin((j + 1) * (0.26 + i * 0.14)) ** 2)}
                width="4"
                height="40"
                rx="2"
                style={{ animationDelay: j * 28 + 120 * i + "ms" }}
              />
            ))}
          </svg>
        </button>
      ))}
    </div>
  );
}
