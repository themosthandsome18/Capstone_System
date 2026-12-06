import { useEffect, useRef, useState } from "react";
import { INSPECTION_PHOTO_ACCEPT, inspectionPhotoProblem, inspectionPhotoUrl } from "../utils/inspectionPhoto";

/** One photo chosen for a new inspection: click or drag and drop. Nothing is sent until the
 * inspection is first saved. */
export function InspectionPhotoPicker({ file, onChange, disabled }) {
  const input = useRef(null);
  const [problem, setProblem] = useState("");
  const [preview, setPreview] = useState("");
  const [unshowable, setUnshowable] = useState(false);
  const [over, setOver] = useState(false);

  useEffect(() => {
    setUnshowable(false);
    if (!file) {
      setPreview("");
      return undefined;
    }
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  function choose(files) {
    if (disabled || !files?.length) return;
    const reason = files.length > 1
      ? "Only one photo can be attached. Choose a single file."
      : inspectionPhotoProblem(files[0]);
    setProblem(reason);
    if (!reason) onChange(files[0]);
  }

  const dropHandlers = {
    onDragOver: (event) => { event.preventDefault(); setOver(true); },
    onDragLeave: () => setOver(false),
    // Without this the browser would leave the form to open the dropped file.
    onDrop: (event) => { event.preventDefault(); setOver(false); choose(event.dataTransfer?.files); },
  };

  return (
    <div className="inspection-photo">
      <input ref={input} type="file" accept={INSPECTION_PHOTO_ACCEPT} className="inspection-photo-input"
        aria-label="Inspection photo file" tabIndex={-1} disabled={disabled}
        onChange={(event) => { choose(event.target.files); event.target.value = ""; }} />
      {file ? (
        <div className="inspection-photo-selected" {...dropHandlers}>
          {preview && !unshowable
            ? <img src={preview} alt="Preview of the chosen file" onError={() => setUnshowable(true)} />
            : <p>No preview for this file. It will still be saved.</p>}
          <div>
            <span className="inspection-photo-name">{file.name}</span>
            <small>Saved with the first save of this inspection.</small>
            <button type="button" disabled={disabled} onClick={() => { setProblem(""); onChange(null); }}>
              Remove photo
            </button>
          </div>
        </div>
      ) : (
        <button type="button" className={`photo-upload-box${over ? " is-over" : ""}`} disabled={disabled}
          onClick={() => input.current.click()} {...dropHandlers}>
          <span>Drag &amp; drop a photo here, or click to upload</span>
          <small>One JPG, PNG, WebP or HEIC photo, up to 5 MB.</small>
        </button>
      )}
      {problem ? <p role="alert" className="sanitation-error-text">{problem}</p> : null}
    </div>
  );
}

/** A stored inspection photo, read only. */
export function SavedInspectionPhoto({ value }) {
  const [failed, setFailed] = useState(false);
  const url = inspectionPhotoUrl(value);
  useEffect(() => setFailed(false), [url]);
  if (!url) return <p className="inspection-photo-note">A photo reference is recorded but cannot be displayed.</p>;
  if (failed) return <p className="inspection-photo-note">The photo could not be loaded.</p>;
  return (
    <a className="inspection-photo-saved" href={url} target="_blank" rel="noopener noreferrer">
      <img src={url} alt="Attached to this inspection" onError={() => setFailed(true)} />
    </a>
  );
}
