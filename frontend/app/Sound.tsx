"use client";
import { useEffect, useRef } from "react";

// Perspective projection of a twisted, corrugated torus. Draw back to front.
export default function Sound({ active }: { active: boolean }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const canvas = ref.current!,
      ctx = canvas.getContext("2d");
    if (!ctx) return;
    const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
    let frame = 0,
      last = 0,
      t = 0,
      dx = 0,
      dy = 0,
      x = 0,
      y = 0;
    const parent = canvas.parentElement!;
    function move(e: PointerEvent) {
      const box = parent.getBoundingClientRect();
      dx = (e.clientX - box.left) / box.width - 0.5;
      dy = (e.clientY - box.top) / box.height - 0.5;
    }
    function reset() {
      dx = dy = 0;
    }
    function draw(ms: number) {
      frame = requestAnimationFrame(draw);
      if (document.hidden || ms - last < 33 || (motion.matches && last)) return;
      last = ms;
      t += active ? 0.04 : 0.009;
      x += (dx - x) * 0.08;
      y += (dy - y) * 0.08;
      const size = canvas.clientWidth,
        scale = Math.min(2, window.devicePixelRatio);
      if (canvas.width !== Math.round(size * scale))
        canvas.width = canvas.height = Math.round(size * scale);
      ctx!.setTransform(scale, 0, 0, scale, 0, 0);
      ctx!.clearRect(0, 0, size, size);
      const rot = 0.54 + 0.18 * Math.cos(t) + y * 0.6,
        ca = Math.cos(rot),
        sa = Math.sin(rot);
      const dots: number[][] = [];
      for (let i = 0; i < 144; i++) {
        let u = (i * Math.PI) / 72 + t * 0.34;
        for (let k = 0; k < 38; k++) {
          const v = (k * Math.PI) / 19 + 0.5 * Math.sin(u * 4 + t);
          const tube =
            0.24 +
            0.095 * Math.sin(3 * u + t) +
            (active ? 0.07 * Math.sin(7 * u + t * 4) : 0);
          const r = 1 + tube * Math.cos(v) + 0.065 * Math.cos(4 * u - t);
          const a = r * Math.cos(u),
            b = r * Math.sin(u),
            c = tube * Math.sin(v) + 0.29 * Math.sin(2 * u + t);
          const z = b * sa + c * ca,
            py = b * ca - c * sa,
            px = a * Math.cos(x) - z * Math.sin(x);
          const f = (size * 0.323) / (1 - 0.21 * z),
            light = 0.5 + 0.5 * Math.sin(v + 0.7 * Math.cos(u * 3 + t) + u);
          dots.push([px * f + size / 2, py * f + size / 2, z, light]);
        }
      }
      dots.sort((a, b) => a[2] - b[2]);
      for (const [a, b, z, l] of dots) {
        const rad = ((0.85 + 0.7 * l + 0.42 * z) * size) / 400;
        ctx!.fillStyle =
          "hsl(" +
          (8 + 32 * l) +
          " 88% " +
          (42 + l * 42 + z * 9) +
          "% / " +
          (0.55 + l * 0.27 + z * 0.18) +
          ")";
        ctx!.beginPath();
        ctx!.arc(a, b, rad, 0, Math.PI * 2);
        ctx!.fill();
      }
    }
    parent.addEventListener("pointermove", move);
    parent.addEventListener("pointerleave", reset);
    frame = requestAnimationFrame(draw);
    return () => {
      cancelAnimationFrame(frame);
      parent.removeEventListener("pointermove", move);
      parent.removeEventListener("pointerleave", reset);
    };
  }, [active]);
  return <canvas ref={ref} className="sound" aria-hidden="true" />;
}
