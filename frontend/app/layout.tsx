import "@fontsource-variable/fraunces";
import "@fontsource-variable/plus-jakarta-sans";
import "./style.css";
import "./studio.css";
import "./wave.css";
import "./access.css";
import "./motion.css";
export const metadata = { title: "VoiceLedger · Business workspace" };
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        <script
          dangerouslySetInnerHTML={{
            // Keep the saved palette through hydration, including a root reset.
            __html: `(() => {
              const root = document.documentElement;
              let theme = "Burgundy";
              try {
                const saved = localStorage.getItem("vl.theme");
                if (saved === "Midnight" || saved === "Lagoon") theme = saved;
              } catch {}
              const restore = () => {
                if (root.dataset.vlTheme !== theme) root.dataset.vlTheme = theme;
              };
              restore();
              const guard = new MutationObserver(restore);
              guard.observe(root, { attributes: true, attributeFilter: ["data-vl-theme"] });
              window.addEventListener("vl-theme-ready", () => guard.disconnect(), { once: true });
            })();`,
          }}
        />
      </head>
      <body>{children}</body>
    </html>
  );
}
