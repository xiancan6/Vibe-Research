import { api } from "@/lib/api";
import { storageGet, storageSet } from "@/lib/storage";

export interface Note {
  id: string;
  kind: string;
  title: string;
  content: string;
  ts: number;
}

const KEY = "vr-notes";
const MAX = 200;
const CLOUD_READY_KEY = "vr-notes-cloud-ready";

function isNote(value: unknown): value is Note {
  if (!value || typeof value !== "object") return false;
  const note = value as Record<string, unknown>;
  return (
    typeof note.id === "string" && note.id.length > 0 &&
    typeof note.kind === "string" &&
    typeof note.title === "string" &&
    typeof note.content === "string" &&
    typeof note.ts === "number" && Number.isFinite(note.ts)
  );
}

function normalizeNotes(value: unknown): Note[] | null {
  if (!Array.isArray(value) || !value.every(isNote)) return null;
  const ids = new Set<string>();
  for (const note of value) {
    if (ids.has(note.id)) return null;
    ids.add(note.id);
  }
  return value.slice(0, MAX);
}

function cloudReady(): boolean {
  return storageGet(CLOUD_READY_KEY) === "1";
}

function markCloudReady() {
  storageSet(CLOUD_READY_KEY, "1");
}

function writeLocal(notes: Note[]): Note[] {
  const next = notes.slice(0, MAX);
  storageSet(KEY, JSON.stringify(next));
  return next;
}

function syncNotes(notes: Note[]) {
  void api.saveUserData("notes", notes).then(markCloudReady).catch(() => {});
}

export function loadNotes(): Note[] {
  try {
    return normalizeNotes(JSON.parse(storageGet(KEY) || "[]")) || [];
  } catch {
    return [];
  }
}

function persist(notes: Note[]): Note[] {
  const next = writeLocal(notes);
  syncNotes(next);
  return next;
}

export function addNote(kind: string, title: string, content: string): Note[] {
  const note: Note = {
    id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
    kind,
    title,
    content,
    ts: Date.now(),
  };
  return persist([note, ...loadNotes()]);
}

export function deleteNote(id: string): Note[] {
  return persist(loadNotes().filter((note) => note.id !== id));
}

export function clearNotes() {
  persist([]);
}

export async function loadCloudNotes(): Promise<Note[] | null> {
  try {
    const remote = normalizeNotes(await api.userData<unknown>("notes"));
    if (remote === null) return null;
    const local = loadNotes();
    if (remote.length > 0 || local.length === 0 || cloudReady()) {
      writeLocal(remote);
      markCloudReady();
      return remote;
    }
    await api.saveUserData("notes", local);
    markCloudReady();
  } catch {
    /* Keep the browser cache when the cloud endpoint is unavailable. */
  }
  return null;
}
