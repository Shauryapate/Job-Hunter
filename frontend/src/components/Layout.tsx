import { useEffect, useRef, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { Icon } from "./icons";
import { NAV_ITEMS, type NavItem } from "./navItems";

const GROUPS: NonNullable<NavItem["group"]>[] = [1, 2, 3, "foot"];

function NavLinks({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <>
      {GROUPS.map((group) => (
        <ul key={group} className={`nav-group${group === "foot" ? " nav-foot" : ""}`}>
          {NAV_ITEMS.filter((item) => (item.group ?? 1) === group).map((item) => (
            <li key={item.to}>
              <NavLink
                to={item.to}
                end={item.to === "/"}
                onClick={onNavigate}
                className={`nav-link${item.phase ? " is-later" : ""}`}
              >
                <Icon path={item.icon} size={18} />
                {item.label}
                {item.phase && <span className="nav-slot">Phase {item.phase}</span>}
              </NavLink>
            </li>
          ))}
        </ul>
      ))}
    </>
  );
}

export default function Layout() {
  const [menuOpen, setMenuOpen] = useState(false);
  const { pathname } = useLocation();
  const openRef = useRef<HTMLButtonElement>(null);
  const closeRef = useRef<HTMLButtonElement>(null);
  const wasOpen = useRef(false);
  const menuRef = useRef<HTMLDivElement>(null);
  const railRef = useRef<HTMLElement>(null);
  const topRef = useRef<HTMLElement>(null);
  const mainRef = useRef<HTMLElement>(null);

  useEffect(() => {
    setMenuOpen(false);
  }, [pathname]);

  // The menu is a dialog: Escape closes it, focus goes in on open and back out on close,
  // Tab stays inside it, and the page behind is inert while it is open.
  useEffect(() => {
    if (!menuOpen) {
      if (wasOpen.current) openRef.current?.focus();
      wasOpen.current = false;
      return;
    }
    wasOpen.current = true;
    closeRef.current?.focus();
    const behind = [railRef.current, topRef.current, mainRef.current];
    behind.forEach((el) => el && (el.inert = true));
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setMenuOpen(false);
      if (e.key === "Tab") keepFocusIn(e);
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      behind.forEach((el) => el && (el.inert = false));
    };
  }, [menuOpen]);

  function keepFocusIn(e: KeyboardEvent) {
    const stops = menuRef.current?.querySelectorAll<HTMLElement>("a[href], button:not([disabled])");
    if (!stops || stops.length === 0) return;
    const first = stops[0];
    const last = stops[stops.length - 1];
    const active = document.activeElement;
    const inside = menuRef.current?.contains(active) ?? false;
    if (e.shiftKey ? active === first || !inside : active === last || !inside) {
      e.preventDefault();
      (e.shiftKey ? last : first).focus();
    }
  }

  return (
    <div className="shell">
      <aside ref={railRef} className="rail">
        <div className="rail-head">
          <span className="wordmark">JobHunter</span>
        </div>
        <nav aria-label="Main" className="nav">
          <NavLinks />
        </nav>
      </aside>

      <div className="shell-body">
        <header ref={topRef} className="topbar">
          <button
            ref={openRef}
            type="button"
            className="btn-icon"
            aria-label="Open menu"
            aria-expanded={menuOpen}
            onClick={() => setMenuOpen(true)}
          >
            <Icon name="menu" size={20} />
          </button>
          <span className="wordmark">JobHunter</span>
        </header>

        {menuOpen && (
          <div ref={menuRef} className="menu" role="dialog" aria-modal="true" aria-label="Menu">
            <button
              type="button"
              aria-label="Close menu"
              className="menu-backdrop"
              onClick={() => setMenuOpen(false)}
            />
            <nav aria-label="Main" className="menu-panel">
              <div className="menu-head">
                <span className="wordmark">JobHunter</span>
                <button
                  ref={closeRef}
                  type="button"
                  className="btn-icon"
                  aria-label="Close menu"
                  onClick={() => setMenuOpen(false)}
                >
                  <Icon name="close" size={20} />
                </button>
              </div>
              <div className="nav">
                <NavLinks onNavigate={() => setMenuOpen(false)} />
              </div>
            </nav>
          </div>
        )}

        <main ref={mainRef} className="shell-main">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
