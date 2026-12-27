// The camera's picture, read until a code is found. It is off whenever it is not needed.
import { useEffect, useRef, useState } from "react";

import { watch, type Detector } from "./detector";

function problemWords(error: unknown): string {
  const name = (error as { name?: string }).name;
  if (name === "NotAllowedError" || name === "SecurityError") {
    return "The camera was not allowed. Type the number under the bars";
  }
  if (name === "NotFoundError" || name === "OverconstrainedError") {
    return "No camera was found. Type the number under the bars";
  }
  return "The camera did not start. Type the number under the bars";
}

/** Why there can be no camera here, or "" when one may be asked for. */
export function cameraMissing(): string {
  if (!window.isSecureContext) {
    return "The camera works only over HTTPS. Type the number under the bars";
  }
  return typeof navigator.mediaDevices?.getUserMedia === "function"
    ? ""
    : "This browser offers no camera. Type the number under the bars";
}

export function Camera({
  detector,
  onCode,
}: {
  detector: Detector;
  onCode: (code: string) => void;
}) {
  const video = useRef<HTMLVideoElement>(null);
  const [problem, setProblem] = useState("");
  const [visible, setVisible] = useState(() => document.visibilityState === "visible");
  const found = useRef(onCode);
  found.current = onCode;

  useEffect(() => {
    const changed = () => setVisible(document.visibilityState === "visible");
    document.addEventListener("visibilitychange", changed);
    return () => document.removeEventListener("visibilitychange", changed);
  }, []);

  useEffect(() => {
    if (!visible) return;
    let stream: MediaStream | undefined;
    let stopWatching = () => {};
    let ended = false;
    const stop = () => {
      ended = true;
      stopWatching();
      for (const track of stream?.getTracks() ?? []) track.stop();
    };
    void (async () => {
      try {
        stream = await navigator.mediaDevices.getUserMedia({
          video: { facingMode: { ideal: "environment" } },
        });
        // It may have been left while the person was being asked.
        if (ended || !video.current) return stop();
        video.current.srcObject = stream;
        await video.current.play();
        if (ended) return;
        stopWatching = watch(
          video.current,
          detector,
          (code) => {
            stop();
            found.current(code);
          },
          () => {
            stop();
            setProblem("The barcode reader stopped working. Type the number under the bars");
          },
        );
      } catch (error) {
        if (!ended) setProblem(problemWords(error));
      }
    })();
    return stop;
  }, [detector, visible]);

  if (problem) return <p role="status">{problem}</p>;
  return <video ref={video} className="camera" muted playsInline aria-label="Camera" />;
}
