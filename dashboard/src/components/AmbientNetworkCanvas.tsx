import { useEffect, useRef } from "react";

interface Node3D {
  x: number;
  y: number;
  z: number;
  vx: number;
  vy: number;
  phase: number;
  radius: number;
}

export function AmbientNetworkCanvas({ variant }: { variant: "login" | "rail" }) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    let raf = 0;
    let width = 0;
    let height = 0;

    const resize = () => {
      const parent = canvas.parentElement;
      width = parent ? parent.clientWidth : window.innerWidth;
      height = parent ? parent.clientHeight : window.innerHeight;
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = Math.max(1, Math.floor(width * dpr));
      canvas.height = Math.max(1, Math.floor(height * dpr));
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    resize();
    window.addEventListener("resize", resize);

    const count = variant === "login" ? 30 : 12;
    const nodes: Node3D[] = Array.from({ length: count }, (_, i) => ({
      x: (Math.random() - 0.5) * (variant === "login" ? 1.1 : 0.8),
      y: (Math.random() - 0.5) * 1.1,
      z: 0.25 + Math.random() * 0.9,
      vx: (Math.random() - 0.5) * 0.00045,
      vy: (Math.random() - 0.5) * 0.00045,
      phase: (i / count) * Math.PI * 2,
      radius: variant === "login" ? 3.5 + Math.random() * 3.5 : 2.5 + Math.random() * 2.5,
    }));

    const render = (now: number) => {
      const t = now * 0.001;
      ctx.clearRect(0, 0, width, height);

      const projected = nodes.map((n) => {
        n.x += n.vx + Math.sin(t * 0.4 + n.phase) * 0.00015;
        n.y += n.vy + Math.cos(t * 0.35 + n.phase) * 0.00015;
        if (n.x > 0.6) n.x = -0.6;
        if (n.x < -0.6) n.x = 0.6;
        if (n.y > 0.6) n.y = -0.6;
        if (n.y < -0.6) n.y = 0.6;

        const scale = 1 / (0.65 + n.z);
        return {
          px: width * 0.5 + n.x * width * scale,
          py: height * 0.5 + n.y * height * scale,
          r: n.radius * scale,
          alpha: variant === "login" ? 0.35 * scale : 0.22 * scale,
        };
      });

      // Connection lines
      const maxDist = variant === "login" ? 170 : 120;
      ctx.lineWidth = 1;
      for (let i = 0; i < projected.length; i++) {
        for (let j = i + 1; j < projected.length; j++) {
          const dx = projected[i].px - projected[j].px;
          const dy = projected[i].py - projected[j].py;
          const d = Math.hypot(dx, dy);
          if (d < maxDist) {
            const a = (1 - d / maxDist) * (variant === "login" ? 0.2 : 0.14);
            ctx.strokeStyle = `rgba(73, 176, 164, ${a.toFixed(3)})`;
            ctx.beginPath();
            ctx.moveTo(projected[i].px, projected[i].py);
            ctx.lineTo(projected[j].px, projected[j].py);
            ctx.stroke();
          }
        }
      }

      // Wireframe diamond/node markers
      for (const p of projected) {
        ctx.strokeStyle = `rgba(132, 199, 192, ${p.alpha.toFixed(3)})`;
        ctx.fillStyle = `rgba(20, 184, 166, ${(p.alpha * 0.45).toFixed(3)})`;
        ctx.beginPath();
        ctx.moveTo(p.px, p.py - p.r);
        ctx.lineTo(p.px + p.r, p.py);
        ctx.lineTo(p.px, p.py + p.r);
        ctx.lineTo(p.px - p.r, p.py);
        ctx.closePath();
        ctx.fill();
        ctx.stroke();
      }

      raf = requestAnimationFrame(render);
    };

    raf = requestAnimationFrame(render);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("resize", resize);
    };
  }, [variant]);

  return <canvas ref={canvasRef} className="ambient-canvas" aria-hidden="true" />;
}
