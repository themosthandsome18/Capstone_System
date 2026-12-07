// A photo thumbnail that opens a full-size preview. A photo that fails to load shows
// nothing, as before, so there is never an empty preview to open.
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { FiX } from "react-icons/fi";

export default function EvidencePhoto({ url, alt, style }) {
  const [failed, setFailed] = useState(false);
  const [open, setOpen] = useState(false);
  const thumbnailRef = useRef(null);

  useEffect(() => setFailed(false), [url]);

  function close() {
    setOpen(false);
    thumbnailRef.current?.focus();
  }

  if (failed) return null;

  return (
    <>
      <button
        ref={thumbnailRef}
        type="button"
        className="community-photo-button"
        aria-label={`View full size: ${alt}`}
        aria-haspopup="dialog"
        onClick={() => setOpen(true)}
      >
        <img src={url} alt={alt} style={style} onError={() => { setFailed(true); setOpen(false); }} />
      </button>
      {open ? <PhotoPreview url={url} alt={alt} onClose={close} /> : null}
    </>
  );
}

function PhotoPreview({ url, alt, onClose }) {
  const closeRef = useRef(null);
  const linkRef = useRef(null);

  useEffect(() => {
    closeRef.current?.focus();
  }, []);

  function onKeyDown(event) {
    if (event.key === "Escape") {
      event.preventDefault();
      onClose();
    } else if (event.key === "Tab") {
      // The close button and the link are the only stops, so Tab alternates between them.
      event.preventDefault();
      (document.activeElement === closeRef.current ? linkRef : closeRef).current?.focus();
    }
  }

  return createPortal(
    <div
      className="photo-preview-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label="Photo preview"
      tabIndex={-1}
      onKeyDown={onKeyDown}
      onClick={(event) => { if (event.target === event.currentTarget) onClose(); }}
    >
      <button ref={closeRef} type="button" className="photo-preview-close" aria-label="Close photo" onClick={onClose}>
        <FiX aria-hidden="true" />
      </button>
      <img className="photo-preview-image" src={url} alt={alt} />
      <a ref={linkRef} className="photo-preview-link" href={url} target="_blank" rel="noopener noreferrer">
        Open in new tab
      </a>
    </div>,
    document.body
  );
}
