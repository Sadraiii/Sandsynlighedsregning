// Desktop integrations for the import page: native drag and drop, file/folder pickers, downloads.
// Everything here degrades gracefully in a plain browser (vite dev), where Tauri APIs are absent.
import { isTauri } from "@tauri-apps/api/core";
import { getCurrentWebview } from "@tauri-apps/api/webview";
import { open } from "@tauri-apps/plugin-dialog";
import { useEffect, useRef, useState } from "react";

export const inTauri: boolean = isTauri();

export type DragState = "idle" | "dragging";

/**
 * Full-window drag and drop. In Tauri the webview reports absolute paths of dropped files and folders.
 * In a browser HTML5 drops carry no paths, so `onBrowserDrop` is called to explain the fallback.
 */
export function useFileDrop(onPaths: (paths: string[]) => void, onBrowserDrop: () => void): DragState {
  const [state, setState] = useState<DragState>("idle");
  const handlers = useRef({ onPaths, onBrowserDrop });
  handlers.current = { onPaths, onBrowserDrop };

  useEffect(() => {
    if (inTauri) {
      let unlisten: (() => void) | null = null;
      let cancelled = false;
      getCurrentWebview()
        .onDragDropEvent((e) => {
          const p = e.payload;
          if (p.type === "enter" || p.type === "over") setState("dragging");
          else if (p.type === "leave") setState("idle");
          else {
            setState("idle");
            if (p.paths.length) handlers.current.onPaths(p.paths);
          }
        })
        .then((fn) => {
          if (cancelled) fn();
          else unlisten = fn;
        })
        .catch(() => undefined);
      return () => {
        cancelled = true;
        unlisten?.();
      };
    }
    // Browser: count enter/leave pairs so moving over child elements does not flicker the overlay.
    let depth = 0;
    const hasFiles = (e: DragEvent) => Array.from(e.dataTransfer?.types ?? []).includes("Files");
    const enter = (e: DragEvent) => {
      if (!hasFiles(e)) return;
      depth += 1;
      setState("dragging");
    };
    const over = (e: DragEvent) => {
      if (hasFiles(e)) e.preventDefault(); // allow drop, stop the browser opening the file
    };
    const leave = () => {
      depth = Math.max(0, depth - 1);
      if (depth === 0) setState("idle");
    };
    const drop = (e: DragEvent) => {
      if (!hasFiles(e)) return;
      e.preventDefault();
      depth = 0;
      setState("idle");
      handlers.current.onBrowserDrop();
    };
    window.addEventListener("dragenter", enter);
    window.addEventListener("dragover", over);
    window.addEventListener("dragleave", leave);
    window.addEventListener("drop", drop);
    return () => {
      window.removeEventListener("dragenter", enter);
      window.removeEventListener("dragover", over);
      window.removeEventListener("dragleave", leave);
      window.removeEventListener("drop", drop);
    };
  }, []);
  return state;
}

const asList = (v: string | string[] | null): string[] => (v === null ? [] : Array.isArray(v) ? v : [v]);

export async function chooseFolders(): Promise<string[]> {
  return asList(await open({ directory: true, multiple: true, title: "Choose folders to import" }));
}

export async function chooseFiles(): Promise<string[]> {
  return asList(
    await open({
      multiple: true,
      title: "Choose files to import",
      filters: [
        { name: "Course material", extensions: ["pdf", "html", "htm", "txt", "md"] },
        { name: "PDF", extensions: ["pdf"] },
      ],
    }),
  );
}

/** Save a Blob via a temporary object URL; works in WebView2 and browsers where plain links may not. */
export function saveBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}
