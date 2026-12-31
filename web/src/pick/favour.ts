// Whether the picker favours what was not played lately. Remembered on this device.
const KEY = "bowershelf.pick.favour";

export function favouring(): boolean {
  try {
    return localStorage.getItem(KEY) !== "off";
  } catch {
    return true;
  }
}

export function setFavouring(on: boolean): void {
  try {
    localStorage.setItem(KEY, on ? "on" : "off");
  } catch {
    // Private windows may refuse storage; the choice then lasts until reload.
  }
}
