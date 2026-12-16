"use client";
import Link from "next/link";
import { useState } from "react";
import { Menu, Moon, Sparkles, X } from "lucide-react";
import { AdSlot, ConsentSettings } from "@/components/ads/AdControls";
const links = [["UKF Converter", "/convert"], ["Document Converter", "/document-converter"], ["Compare Formats", "/compare"], ["Format Explorer", "/format-explorer"], ["Documentation", "/docs"], ["Developers", "/developers"], ["Pricing", "/pricing"]];
export function Navbar() {
  const [open, setOpen] = useState(false), [dark, setDark] = useState(true);
  function toggleTheme() {
    const next = !dark;
    setDark(next);
    if (next) delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = "light";
    try { localStorage.setItem("ukf-theme", next ? "dark" : "light"); } catch {}
  }
  return <header className="nav">
    <div className="nav-frame">
      <Link className="nav-brand" href="/" aria-label="UKF home"><span className="nav-brandmark" aria-hidden="true"><span /></span></Link>
      <nav id="primary-navigation" className={`navlinks${open ? " is-open" : ""}`} aria-label="Main navigation">
        {[["Convert", "/convert"], ["Documents", "/document-converter"], ["Compare", "/compare"], ["Formats", "/format-explorer"], ["Docs", "/docs"], ["Developers", "/developers"], ["Pricing", "/pricing"], ["Account", "/dashboard"]].map(([name, href]) => <Link key={name} href={href} onClick={() => setOpen(false)}>{name}</Link>)}
      </nav>
      <div className="navright">
        <button className="btn theme" aria-label="Toggle theme" onClick={toggleTheme}><Moon size={15} /></button>
        <Link className="btn btn-primary nav-cta" href="/convert"><Sparkles size={15} /><span>Get started</span></Link>
        <button className="btn mobile-menu" aria-label={open ? "Close navigation" : "Open navigation"} aria-expanded={open} aria-controls="primary-navigation" onClick={() => setOpen(!open)}>{open ? <X size={17} /> : <Menu size={17} />}</button>
      </div>
    </div>
  </header>;
}
export function Footer() { return <footer className="footer"><div className="shell footer-inner"><div>© 2026 UKF · Universal Knowledge Format</div><nav className="footerlinks">{[["Product","/convert"],["Document tools","/document-converter"],["Compare","/compare"],["Format explorer","/format-explorer"],["Guides","/learn"],["Documentation","/docs"],["Developers","/developers"],["Pricing","/pricing"],["Privacy","/privacy"],["Terms","/terms"]].map(([n,h])=><Link key={n} href={h}>{n}</Link>)}<ConsentSettings/></nav></div></footer> }
export { AdSlot };
