import "@fontsource-variable/dm-sans";
import "@fontsource-variable/manrope";
import "./style.css";
export const metadata = { title: "VoiceLedger · Business workspace" };
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
