import type { User } from "./api/types";

export function personName(users: readonly User[], id: string): string {
  if (id === "shared") return "Shared";
  return users.find((user) => user.id === id)?.display_name ?? "Someone";
}
