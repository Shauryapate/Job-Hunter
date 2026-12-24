import { useEffect, useState } from "react";
import { getMeta } from "../api/client";
import type { AtsKindOut } from "../api/types";

/** The feed systems from GET /api/meta, or null when they could not be read. */
export async function loadAtsKinds(): Promise<AtsKindOut[] | null> {
  try {
    const meta = await getMeta();
    // An older backend (or a test that does not answer meta) has no ats_kinds.
    return Array.isArray(meta?.ats_kinds) ? meta.ats_kinds : null;
  } catch {
    return null;
  }
}

/** undefined while loading, null when meta could not be read, else the feed systems. */
export function useAtsKinds(): AtsKindOut[] | null | undefined {
  const [kinds, setKinds] = useState<AtsKindOut[] | null | undefined>(undefined);
  useEffect(() => {
    let live = true;
    void loadAtsKinds().then((k) => {
      if (live) setKinds(k);
    });
    return () => {
      live = false;
    };
  }, []);
  return kinds;
}
