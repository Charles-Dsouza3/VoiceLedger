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
            __html: `try {
          const theme = localStorage.getItem("vl.theme");
          document.documentElement.dataset.theme =
            ["Midnight", "Lagoon"].includes(theme) ? theme : "Burgundy";
        } catch {}`,
          }}
        />
      </head>
      <body>{children}</body>
    </html>
  );
}
