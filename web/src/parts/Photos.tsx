// A copy's photos: add, look, choose the cover, delete.
import { useId, useState } from "react";

import { api, messageOf } from "../api/client";
import type { Photo, Title } from "../api/types";
import { useLink } from "../local/link";
import { useSession } from "../session";
import { Confirm } from "./Confirm";
import { Dialog } from "./Dialog";
import { ErrorNote } from "./ErrorNote";
import { NEEDS, NeedsConnection, ServerButton } from "./ServerButton";
import { useUndo } from "./useUndo";

interface Failure {
  file: File;
  message: string;
}

export function Photos({
  title,
  copyId,
  onChanged,
}: {
  title: Title;
  copyId: string;
  onChanged: () => void;
}) {
  const { settings } = useSession();
  const undo = useUndo(onChanged);
  const [sending, setSending] = useState<{ done: number; total: number } | null>(null);
  const [failed, setFailed] = useState<Failure[]>([]);
  const [viewing, setViewing] = useState<Photo | null>(null);
  const [deleting, setDeleting] = useState<Photo | null>(null);
  const [problem, setProblem] = useState("");
  const input = useId();
  const offline = useLink().state !== "online";
  const photos = title.photos.filter((photo) => photo.copy_id === copyId);

  async function send(files: File[]) {
    const failures: Failure[] = [];
    setFailed([]);
    for (const [done, file] of files.entries()) {
      setSending({ done, total: files.length });
      try {
        if (file.size > settings.photo_max_bytes) throw new Error("too large");
        await api.upload(`/copies/${copyId}/photos`, file);
      } catch (error) {
        const tooLarge = file.size > settings.photo_max_bytes;
        failures.push({ file, message: tooLarge ? "That photo is too big" : messageOf(error) });
      }
    }
    setSending(null);
    setFailed(failures);
    onChanged();
  }

  async function useAsCover(photo: Photo) {
    setProblem("");
    try {
      await api.patch(`/titles/${title.id}`, title.version, { cover_photo_id: photo.id });
      setViewing(null);
    } catch (error) {
      setProblem(messageOf(error));
    }
    onChanged();
  }

  return (
    <div className="photos">
      {photos.map((photo, index) => (
        <button
          key={photo.id}
          type="button"
          className="thumb"
          aria-label={`View photo ${index + 1}`}
          onClick={() => setViewing(photo)}
        >
          <img className="cover" src={`/api/v1/photos/${photo.id}?size=small`} alt="" />
        </button>
      ))}
      <label htmlFor={input} className="visually-hidden">
        Add photos
      </label>
      <input
        id={input}
        type="file"
        accept="image/jpeg,image/png"
        multiple
        disabled={offline || sending !== null || title.copies.some((c) => c.id === copyId && c.waiting)}
        title={offline ? NEEDS : undefined}
        onChange={(event) => {
          const files = [...(event.target.files ?? [])];
          event.target.value = "";
          if (files.length) void send(files);
        }}
      />
      {sending ? (
        <div className="progress" role="status">
          <progress value={sending.done} max={sending.total} />
          <span>
            Sending photo {sending.done + 1} of {sending.total}
          </span>
        </div>
      ) : null}
      {failed.map((failure, index) => (
        <p className="form-error" role="alert" key={index}>
          {failure.file.name}: {failure.message}{" "}
          <button type="button" onClick={() => void send([failure.file])}>
            Retry
          </button>
        </p>
      ))}
      {viewing ? (
        <Dialog title="Photo" className="wide" onClose={() => setViewing(null)}>
          <img
            className="photo-full"
            src={`/api/v1/photos/${viewing.id}?size=large`}
            alt={`Photo of ${title.name}`}
          />
          <ErrorNote message={problem} />
          <NeedsConnection />
          <div className="dialog-actions">
            <ServerButton
              onClick={() => {
                setDeleting(viewing);
                setViewing(null);
              }}
            >
              Delete
            </ServerButton>
            <ServerButton onClick={() => void useAsCover(viewing)}>Use as cover</ServerButton>
            <button type="button" className="primary" onClick={() => setViewing(null)}>
              Close
            </button>
          </div>
        </Dialog>
      ) : null}
      {deleting ? (
        <Confirm
          title="Delete this photo?"
          message="It goes to the bin for 30 days."
          action="Delete"
          onClose={() => setDeleting(null)}
          onConfirm={() =>
            undo.remove(`/photos/${deleting.id}?version=${deleting.version}`, "Photo deleted")
          }
        />
      ) : null}
    </div>
  );
}
