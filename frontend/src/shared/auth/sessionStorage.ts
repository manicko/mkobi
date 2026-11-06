/** Namespace for session-owned records. Keep unrelated browser storage intact. */
export const AUTHENTICATED_SESSION_STORAGE_PREFIX = 'mkobi-auth-session:'

export function clearAuthenticatedSessionStorage(): void {
  try {
    for (let index = sessionStorage.length - 1; index >= 0; index -= 1) {
      const key = sessionStorage.key(index)
      if (key?.startsWith(AUTHENTICATED_SESSION_STORAGE_PREFIX)) sessionStorage.removeItem(key)
    }
  } catch {
    // Revocation and remote logout still proceed when storage is unavailable.
  }
}
