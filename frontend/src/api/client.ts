export type MediaType = "movie" | "tv";

export type LibraryStatus =
  | "Watching"
  | "Up Next"
  | "Plan to Watch"
  | "On Hold"
  | "Dropped"
  | "Completed";

export interface WatchProviderItem {
  provider_id: number;
  provider_name: string;
  logo_path: string | null;
  display_priority: number;
}

export interface WatchProviderCountry {
  country_code: string;
  link: string | null;
  flatrate: WatchProviderItem[];
  rent: WatchProviderItem[];
  buy: WatchProviderItem[];
  free: WatchProviderItem[];
}

export interface MediaSummary {
  tmdb_id: number;
  media_type: MediaType;
  title: string;
  original_title: string | null;
  overview: string;
  poster_path: string | null;
  backdrop_path: string | null;
  release_date: string | null;
  year: string | null;
  vote_average: number;
  vote_count: number;
  genres: string[];
  in_library: boolean;
  library_status: string | null;
  source: "local_fts" | "tmdb" | "cache";
}

export interface SharedLibraryTitle {
  tmdb_id: number;
  media_type: MediaType;
  title: string;
  status: string;
  poster_path: string | null;
  character: string | null;
}

export interface CastMember {
  id: number;
  name: string;
  character: string | null;
  profile_path: string | null;
  order: number;
  shared_titles: SharedLibraryTitle[];
}

export interface CrewMember {
  id: number;
  name: string;
  job: string;
  department: string;
  profile_path: string | null;
  shared_titles: SharedLibraryTitle[];
}

export interface SeasonSummary {
  id: number | null;
  season_number: number;
  name: string;
  overview: string;
  poster_path: string | null;
  air_date: string | null;
  episode_count: number;
}

export interface EpisodeItem {
  id: number;
  episode_number: number;
  season_number: number;
  name: string;
  overview: string;
  air_date: string | null;
  runtime: number | null;
  still_path: string | null;
  vote_average: number;
}

export interface SeasonDetailResponse {
  tmdb_id: number;
  season_number: number;
  name: string;
  overview: string;
  air_date: string | null;
  poster_path: string | null;
  episodes: EpisodeItem[];
  cache_status: "fresh" | "stale_revalidating" | "fetched";
}

export interface BingeMetrics {
  total_episodes: number;
  average_runtime_min: number;
  total_minutes: number;
  hours_label: string;
  days_at_2h_per_day: number;
  weekend_feasible: boolean;
}

export interface LibraryEntry {
  id: number;
  user_id: number;
  tmdb_id: number;
  media_type: MediaType;
  imdb_id: string | null;
  tvdb_id: number | null;
  title: string;
  poster_path: string | null;
  status: LibraryStatus;
  rating: number | null;
  rewatch_count: number;
  notes: string | null;
  added_at: string;
  updated_at: string;
}

export interface MediaDetail {
  tmdb_id: number;
  media_type: MediaType;
  title: string;
  original_title: string | null;
  tagline: string | null;
  overview: string;
  status: string | null;
  poster_path: string | null;
  backdrop_path: string | null;
  release_date: string | null;
  year: string | null;
  runtime: number | null;
  episode_run_time: number[];
  number_of_seasons: number | null;
  number_of_episodes: number | null;
  vote_average: number;
  vote_count: number;
  imdb_rating: number | null;
  imdb_votes: number | null;
  genres: string[];
  keywords: string[];
  origin_country: string[];
  original_language: string | null;
  networks: string[];
  external_ids: {
    imdb_id: string | null;
    tvdb_id: number | null;
  };
  cast: CastMember[];
  crew: CrewMember[];
  seasons: SeasonSummary[];
  watch_providers: WatchProviderCountry;
  recommendations: MediaSummary[];
  binge_metrics: BingeMetrics;
  accent: {
    dominant_hex: string;
    muted_hex: string;
  };
  library_entry: LibraryEntry | null;
  cache_status: "fresh" | "stale_revalidating" | "fetched";
  cached_at: string;
  expires_at: string;
}

export interface PersonCreditItem {
  tmdb_id: number;
  media_type: MediaType;
  title: string;
  character_or_job: string | null;
  poster_path: string | null;
  release_date: string | null;
  vote_average: number;
  in_library: boolean;
  library_status: string | null;
}

export interface PersonDetail {
  id: number;
  name: string;
  biography: string;
  birthday: string | null;
  place_of_birth: string | null;
  known_for_department: string | null;
  profile_path: string | null;
  credits: PersonCreditItem[];
  library_overlap_count: number;
  cache_status: "fresh" | "stale_revalidating" | "fetched";
}

export interface SearchResponse {
  query: string;
  local_results: MediaSummary[];
  remote_results: MediaSummary[];
  tmdb_configured: boolean;
  notice: string | null;
}

export interface TrendingResponse {
  results: MediaSummary[];
  source: "tmdb_cached" | "local_fallback";
  tmdb_configured: boolean;
}

export interface HealthResponse {
  status: "ok" | "degraded";
  app: string;
  version: string;
  sqlite_wal: boolean;
  data_dir_writable: boolean;
  tmdb_configured: boolean;
  default_country: string;
}

export interface CacheStatsResponse {
  tmdb_client: {
    tmdb_configured: boolean;
    rate_limit_rps: number;
    rate_limit_waits: number;
    rate_limit_wait_seconds: number;
    circuit_state: string;
    circuit_trips: number;
    outbound_api_calls: number;
    outbound_image_calls: number;
    memory_cache_hits: number;
    db_cache_hits: number;
    db_stale_hits: number;
    etag_304_hits: number;
    coalesced_requests: number;
    throttled_429_count: number;
    upstream_errors: number;
    search_lru_entries: number;
    trending_lru_entries: number;
    cache_hit_ratio_percent: number;
  };
  database_counts: Record<string, number>;
  image_cache: {
    cached_files: number;
    used_mb: number;
    max_mb: number;
    ttl_days: number;
  };
}

export interface PublicProfile {
  id: number;
  username: string;
  display_name: string;
  avatar_color: string;
  role: "admin" | "member";
  has_password: boolean;
  has_pin: boolean;
}

export interface UserProfile {
  id: number;
  username: string;
  display_name: string;
  avatar_color: string;
  role: "admin" | "member";
  is_active: boolean;
  spoiler_shield: boolean;
  preferred_country: string;
  has_password: boolean;
  has_pin: boolean;
  using_default_password: boolean;
  impersonated_by_id: number | null;
  impersonated_by_username: string | null;
  created_at: string;
}

export interface AdminUserSummary extends UserProfile {
  library_count: number;
  episode_log_count: number;
}

export function imageProxyUrl(
  path: string | null | undefined,
  size: "w185" | "w300" | "w342" | "w500" | "w780" | "w1280" = "w342"
): string | null {
  if (!path) return null;
  const clean = path.replace(/^\/+/, "");
  return `/api/images/${size}/${clean}`;
}

async function apiFetch<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, {
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
    ...init,
  });
  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`;
    try {
      const err = await resp.json();
      if (err?.detail) detail = String(err.detail);
    } catch {
      // ignore non-json error body
    }
    throw new Error(detail);
  }
  if (resp.status === 204) return undefined as T;
  return resp.json() as Promise<T>;
}

export const api = {
  health: () => apiFetch<HealthResponse>("/api/health"),
  cacheStats: () => apiFetch<CacheStatsResponse>("/api/admin/cache-stats"),
  trending: (mediaType: "all" | "movie" | "tv" = "all") =>
    apiFetch<TrendingResponse>(`/api/discover/trending?media_type=${mediaType}&time_window=week`),
  search: (q: string, localOnly = false) =>
    apiFetch<SearchResponse>(
      `/api/search?q=${encodeURIComponent(q)}&local_only=${localOnly ? "true" : "false"}`
    ),
  detail: (mediaType: MediaType, tmdbId: number, country: string) =>
    apiFetch<MediaDetail>(`/api/media/${mediaType}/${tmdbId}?country=${encodeURIComponent(country)}`),
  season: (tmdbId: number, seasonNumber: number) =>
    apiFetch<SeasonDetailResponse>(`/api/media/tv/${tmdbId}/season/${seasonNumber}`),
  person: (personId: number) => apiFetch<PersonDetail>(`/api/person/${personId}`),
  library: () => apiFetch<LibraryEntry[]>("/api/library"),
  upsertLibrary: (body: {
    tmdb_id: number;
    media_type: MediaType;
    title?: string;
    poster_path?: string | null;
    status: LibraryStatus;
  }) => apiFetch<LibraryEntry>("/api/library", { method: "POST", body: JSON.stringify(body) }),
  removeLibrary: (mediaType: MediaType, tmdbId: number) =>
    apiFetch<void>(`/api/library/${mediaType}/${tmdbId}`, { method: "DELETE" }),

  // Auth & Profile
  profiles: () => apiFetch<PublicProfile[]>("/api/auth/profiles"),
  me: () => apiFetch<UserProfile>("/api/auth/me"),
  login: (body: { username: string; password?: string; pin?: string }) =>
    apiFetch<{ user: UserProfile; access_token: string }>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  logout: () => apiFetch<void>("/api/auth/logout", { method: "POST" }),
  updateMe: (body: {
    display_name?: string;
    avatar_color?: string;
    preferred_country?: string;
    spoiler_shield?: boolean;
    current_password?: string;
    new_password?: string;
    new_pin?: string;
    clear_pin?: boolean;
  }) => apiFetch<UserProfile>("/api/auth/me", { method: "PATCH", body: JSON.stringify(body) }),

  // Admin User Management
  adminUsers: () => apiFetch<AdminUserSummary[]>("/api/admin/users"),
  adminCreateUser: (body: {
    username: string;
    display_name: string;
    password?: string;
    pin?: string;
    role: "admin" | "member";
    avatar_color: string;
    preferred_country: string;
    spoiler_shield: boolean;
  }) => apiFetch<AdminUserSummary>("/api/admin/users", { method: "POST", body: JSON.stringify(body) }),
  adminUpdateUser: (
    userId: number,
    body: {
      display_name?: string;
      role?: "admin" | "member";
      is_active?: boolean;
      password?: string;
      pin?: string;
      clear_pin?: boolean;
      avatar_color?: string;
      preferred_country?: string;
      spoiler_shield?: boolean;
    }
  ) => apiFetch<AdminUserSummary>(`/api/admin/users/${userId}`, { method: "PATCH", body: JSON.stringify(body) }),
  adminDeleteUser: (userId: number) =>
    apiFetch<void>(`/api/admin/users/${userId}`, { method: "DELETE" }),
  adminImpersonate: (userId: number) =>
    apiFetch<{ user: UserProfile; access_token: string }>(`/api/admin/users/${userId}/impersonate`, {
      method: "POST",
    }),
  stopImpersonate: () =>
    apiFetch<{ user: UserProfile; access_token: string }>("/api/auth/stop-impersonate", {
      method: "POST",
    }),
};
