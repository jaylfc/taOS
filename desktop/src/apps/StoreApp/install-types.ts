export interface ProgressSnap {
  state: string;
  percent: number | null;
  bytes_downloaded: number;
  bytes_total: number;
  detail: string;
  error: string | null;
}

export interface InstallState {
  busy: boolean;
  /** The last install did not work. */
  failed: boolean;
  error: string | null;
  progress: ProgressSnap | null;
  /** The base image of an agent framework, fetched after its install. */
  prefetch: string | null;
  prefetching: boolean;
}

/** What the person picked on an app's page. */
export interface Choice { target?: string; variant?: string }

export const IDLE: InstallState = { busy: false, failed: false, error: null, progress: null, prefetch: null, prefetching: false };
