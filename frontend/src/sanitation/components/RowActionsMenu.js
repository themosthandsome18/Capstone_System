// A row's "⋯" (more actions) menu, rendered into document.body with fixed positioning so a
// table's scroll area cannot clip it. Same behaviour and styles as the Tourism Resorts menu:
// Arrow keys move, Home/End jump, Escape/Tab close and return focus to the button.
import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { FiMoreHorizontal } from "react-icons/fi";

const MENU_GAP = 4;
const MENU_EDGE = 8;

export default function RowActionsMenu({ label, items }) {
  const [open, setOpen] = useState(false);
  const [position, setPosition] = useState({ top: 0, left: 0 });
  const buttonRef = useRef(null);
  const menuRef = useRef(null);
  const menuId = useId();

  const close = useCallback((restoreFocus) => {
    setOpen(false);
    if (restoreFocus) buttonRef.current?.focus();
  }, []);

  useLayoutEffect(() => {
    if (!open || !buttonRef.current || !menuRef.current) return;
    const anchor = buttonRef.current.getBoundingClientRect();
    const { offsetWidth: width, offsetHeight: height } = menuRef.current;
    const left = Math.min(Math.max(anchor.right - width, MENU_EDGE), window.innerWidth - width - MENU_EDGE);
    const below = anchor.bottom + MENU_GAP;
    const top = below + height > window.innerHeight - MENU_EDGE && anchor.top - MENU_GAP - height >= MENU_EDGE
      ? anchor.top - MENU_GAP - height
      : below;
    setPosition({ top, left: Math.max(left, MENU_EDGE) });
  }, [open]);

  useEffect(() => {
    if (!open) return undefined;
    menuRef.current?.querySelector('[role="menuitem"]')?.focus();
    const onPointerDown = (event) => {
      if (menuRef.current?.contains(event.target) || buttonRef.current?.contains(event.target)) return;
      close(false);
    };
    const onViewportChange = () => close(false);
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("touchstart", onPointerDown);
    window.addEventListener("resize", onViewportChange);
    window.addEventListener("scroll", onViewportChange, true);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("touchstart", onPointerDown);
      window.removeEventListener("resize", onViewportChange);
      window.removeEventListener("scroll", onViewportChange, true);
    };
  }, [open, close]);

  function onButtonKeyDown(event) {
    if (event.key === "ArrowDown" && !open) {
      event.preventDefault();
      setOpen(true);
    } else if (event.key === "Escape" && open) {
      event.preventDefault();
      close(true);
    }
  }

  function onMenuKeyDown(event) {
    const entries = Array.from(menuRef.current?.querySelectorAll('[role="menuitem"]') || []);
    const index = entries.indexOf(document.activeElement);
    if (event.key === "Escape" || event.key === "Tab") {
      event.preventDefault();
      event.stopPropagation();
      close(true);
    } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const step = event.key === "ArrowDown" ? 1 : -1;
      entries[(index + step + entries.length) % entries.length]?.focus();
    } else if (event.key === "Home" || event.key === "End") {
      event.preventDefault();
      entries[event.key === "Home" ? 0 : entries.length - 1]?.focus();
    }
  }

  return (
    <>
      <button
        ref={buttonRef}
        type="button"
        className="tourism-action-more"
        aria-label={label}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        onClick={() => (open ? close(true) : setOpen(true))}
        onKeyDown={onButtonKeyDown}
      >
        <FiMoreHorizontal aria-hidden="true" />
      </button>
      {open ? createPortal(
        <div
          ref={menuRef}
          id={menuId}
          role="menu"
          aria-label={label}
          className="tourism-actions-menu"
          style={{ top: position.top, left: position.left }}
          onKeyDown={onMenuKeyDown}
        >
          {items.map((item) => (
            <button
              key={item.label}
              type="button"
              role="menuitem"
              tabIndex={-1}
              className={`tourism-actions-menu-item${item.danger ? " is-danger" : ""}`}
              onClick={() => {
                // Focus the menu button first so a dialog returns focus to it.
                close(true);
                item.onSelect();
              }}
            >
              {item.label}
            </button>
          ))}
        </div>,
        document.body,
      ) : null}
    </>
  );
}
