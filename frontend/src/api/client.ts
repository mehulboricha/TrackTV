import {
  clearAllClientCache,
  clearOfflineQueue,
  dedupeInflight,
  enqueueOfflineMutation,
  getIdbCacheEntry,
  getMemCacheEntry,
  invalidateCachePrefixes,
  listOfflineMutations,
  markCachePrefixesStale,
  removeOfflineMutation,
  setCached,
  setMemCached,
  touchCachedTimestamp,
} from "./cache";

export type MediaType = "movie" | "tv";

export type LibraryStatus =
  | "Watching"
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
  hidden: boolean;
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
  cast?: CastMember[];
  crew?: CrewMember[];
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

export const REACTION_TAGS = [
  "Mind-Blown",
  "Cozy",
  "Cried",
  "Tense",
  "Hilarious",
  "Slow Burn",
] as const;

export type ReactionTag = (typeof REACTION_TAGS)[number];

export interface EpisodeLog {
  id: number;
  user_id: number;
  tmdb_id: number;
  season_number: number;
  episode_number: number;
  watched_at: string;
  rewatch_number: number;
  rating: number | null;
  reaction_tag: ReactionTag | null;
  favorite_character: string | null;
  notes: string | null;
}

export interface SeasonProgressSummary {
  season_number: number;
  watched_count: number;
  episode_count: number;
}

export interface RewatchCycle {
  id: number;
  tmdb_id: number;
  media_type: MediaType;
  cycle_number: number;
  started_at: string;
  completed_at: string | null;
  rating: number | null;
  notes: string | null;
}

export interface ShowProgressResponse {
  tmdb_id: number;
  current_rewatch: number;
  rewatch_count: number;
  watched_episodes: EpisodeLog[];
  season_progress: SeasonProgressSummary[];
  rewatch_cycles: RewatchCycle[];
  total_regular_episodes: number;
  watched_regular_count: number;
}

export interface UpNextItem {
  tmdb_id: number;
  title: string;
  poster_path: string | null;
  backdrop_path: string | null;
  library_status: string;
  rewatch_number: number;
  next_season: number;
  next_episode: number;
  next_episode_name: string;
  next_episode_overview: string;
  next_episode_still: string | null;
  next_episode_air_date: string | null;
  next_episode_runtime: number | null;
  watched_count: number;
  total_episodes: number;
  progress_percent: number;
  remaining_minutes: number;
  is_upcoming: boolean;
  days_until_air: number | null;
}

export interface WaitingForSeasonItem {
  tmdb_id: number;
  title: string;
  poster_path: string | null;
  backdrop_path: string | null;
  watched_count: number;
  total_episodes: number;
  status: string;
  next_air_date?: string | null;
}

export interface UpNextQueueResponse {
  items: UpNextItem[];
  waiting_for_season: WaitingForSeasonItem[];
  spoiler_shield: boolean;
}

export interface HiddenTitle {
  id: number;
  tmdb_id: number;
  media_type: MediaType;
  title: string;
  poster_path: string | null;
  year: string | null;
  vote_average: number;
  hidden_at: string;
}

export interface SmartListRule {
  media_type: "all" | "movie" | "tv";
  statuses: string[];
  genres: string[];
  min_rating?: number | null;
  year_min?: number | null;
  year_max?: number | null;
  max_runtime?: number | null;
  added_within_days?: number | null;
  on_streaming: boolean;
}

export interface CustomList {
  id: number;
  name: string;
  description: string | null;
  is_shared?: boolean;
  rule?: SmartListRule | null;
  owner_username?: string | null;
  item_count: number;
  preview_posters: string[];
  created_at: string;
}

export interface HouseholdNudge {
  id: number;
  sender_id: number;
  sender_name: string;
  tmdb_id: number;
  media_type: MediaType;
  title: string;
  poster_path: string | null;
  is_mystery: boolean;
  note: string | null;
  seen: boolean;
  created_at: string;
}

export interface StarterDeckItem {
  tmdb_id: number;
  media_type: MediaType;
  title: string;
  poster_path: string | null;
  year: string | null;
  vote_average: number;
}

export interface CustomListItemView {
  id: number;
  tmdb_id: number;
  media_type: MediaType;
  position: number;
  added_at: string;
  title: string;
  poster_path: string | null;
  year: string | null;
  vote_average: number;
  library_status: string | null;
}

export interface CustomListDetail {
  id: number;
  name: string;
  description: string | null;
  is_shared?: boolean;
  rule?: SmartListRule | null;
  owner_username?: string | null;
  created_at: string;
  items: CustomListItemView[];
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
  reaction_tag: ReactionTag | null;
  rewatch_count: number;
  current_rewatch: number;
  include_specials?: boolean;
  notes: string | null;
  added_at: string;
  updated_at: string;
}

export interface TrailerVideo {
  key: string;
  name: string;
  site: string;
  type: string;
  official: boolean;
}

export interface HouseholdMemberEntry {
  user_id: number;
  username: string;
  display_name: string;
  avatar_color: string;
  status: string;
  rating: number | null;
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
  in_media_server: string[];
  trailers?: TrailerVideo[];
  household_members?: HouseholdMemberEntry[];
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
    daily_telemetry?: Array<{ date: string; calls: number; throttled_429: number }>;
  };
  database_counts: Record<string, number>;
  image_cache: {
    cached_files: number;
    used_mb: number;
    cache_db_mb?: number;
    total_used_mb?: number;
    backups_mb?: number;
    max_mb: number;
    ttl_days: number;
    metadata_ttl_days?: number;
    watch_providers_ttl_days?: number;
  };
}

export interface AdminSettings {
  debug_mode: boolean;
  backups_enabled: boolean;
  https_only: boolean;
  cache_max_mb: number;
  metadata_ttl_days: number;
  watch_providers_ttl_days: number;
  image_cache_ttl_days: number;
  backup_retention_count: number;
  tmdb_rate_limit_rps: number;
  tmdb_configured: boolean;
  tmdb_key_source: "ui" | "env" | "none";
  tmdb_key_hint: string | null;
}

export interface PublicProfile {
  id: number;
  username: string;
  display_name: string;
  avatar_color: string;
  role: "admin" | "member";
  has_password: boolean;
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
  using_default_password: boolean;
  debug_mode: boolean;
  impersonated_by_id: number | null;
  impersonated_by_username: string | null;
  created_at: string;
}

export type ImportFormat =
  | "auto"
  | "tvtime_gdpr"
  | "imdb_csv"
  | "letterboxd"
  | "trakt_json"
  | "simkl"
  | "mal_xml"
  | "tracktv_json";

export interface ImportJob {
  id: number;
  user_id: number;
  source_format: string;
  filename: string;
  status: string;
  total_items: number;
  processed_items: number;
  imported_items: number;
  skipped_items: number;
  failed_items: number;
  checkpoint_index: number;
  errors: string[];
  created_at: string;
  updated_at: string;
  completed_at: string | null;
}

export interface CalendarEvent {
  date: string;
  event_type: "episode" | "movie";
  tmdb_id: number;
  title: string;
  poster_path: string | null;
  season_number: number | null;
  episode_number: number | null;
  episode_name: string | null;
  overview: string;
  library_status: string | null;
  days_until: number;
}

export interface CalendarResponse {
  start_date: string;
  end_date: string;
  timezone: string;
  events: CalendarEvent[];
  upcoming_countdown: CalendarEvent[];
}

export interface CalendarTokenResponse {
  ics_token: string;
  feed_path: string;
}

export type WebhookProvider = "ntfy" | "telegram" | "discord" | "home_assistant";

export interface NotificationChannel {
  id: number;
  provider: WebhookProvider;
  name: string;
  config: Record<string, unknown>;
  notify_episodes: boolean;
  notify_status_changes: boolean;
  is_active: boolean;
  last_notified_at: string | null;
  created_at: string;
}

export interface StatsBreakdownItem {
  label: string;
  count: number;
  minutes: number;
}

export interface HeatmapDay {
  date: string;
  count: number;
  dominant_reaction?: string | null;
  titles?: string[];
}

export interface YearlyWrappedSummary {
  year_label: string;
  total_hours: number;
  total_movies: number;
  total_episodes: number;
  top_genre: string | null;
  top_reaction: string | null;
  top_binged_show: string | null;
  top_binged_episodes: number;
  longest_streak_days: number;
  binge_velocity_eps_per_week: number;
  completion_rate_percent: number;
  drop_rate_percent: number;
}

export interface StatsOverviewResponse {
  wrapped: YearlyWrappedSummary;
  status_counts: Record<string, number>;
  heatmap: HeatmapDay[];
  genres: StatsBreakdownItem[];
  decades: StatsBreakdownItem[];
  countries: StatsBreakdownItem[];
  reactions: StatsBreakdownItem[];
  ratings: StatsBreakdownItem[];
}

export interface SyncStatusResponse {
  imdb_ratings_count: number;
  imdb_last_sync: { last_run_at: string | null; status: string; details: Record<string, unknown> } | null;
  tv_changes_last_sync: { last_run_at: string | null; status: string; details: Record<string, unknown> } | null;
}

export interface RecommendationCard {
  tmdb_id: number;
  media_type: MediaType;
  title: string;
  poster_path: string | null;
  backdrop_path: string | null;
  year: string | null;
  runtime_minutes: number | null;
  original_language: string | null;
  genres: string[];
  vote_average: number;
  imdb_rating: number | null;
  match_percent: number;
  match_reasons: string[];
  in_watchlist: boolean;
  partner_in_watchlist: boolean;
  partner_match_percent: number | null;
}

export interface TasteSignalSummary {
  positive_titles_count: number;
  negative_titles_count: number;
  top_genres: string[];
  top_people: string[];
  avoided_signals: string[];
}

export interface RecommendationsResponse {
  mode: "for_you" | "tonight" | "blend";
  results: RecommendationCard[];
  taste_summary: TasteSignalSummary;
  partner_display_name: string | null;
  pivot_reason?: string | null;
}

export interface CertStatus {
  ca_exists: boolean;
  server_exists: boolean;
  https_active: boolean;
  https_port: number;
  sans: string[];
  fingerprint_sha256: string | null;
  expires_at: string | null;
  ca_fingerprint_sha256: string | null;
  ca_expires_at: string | null;
}

export interface BackupFileSummary {
  filename: string;
  size_bytes: number;
  created_at: string;
}

export interface IntegrationsConfigView {
  media_server_type: string;
  media_server_url: string;
  has_media_server_key: boolean;
  arr_provider: string;
  arr_url: string;
  has_arr_key: boolean;
  ai_provider: string;
  ai_model: string;
  ai_base_url: string;
  has_ai_key: boolean;
}

export type ServerType = "jellyfin" | "plex" | "emby" | "generic";

export interface MediaServerToken {
  id: number;
  server_type: ServerType;
  name: string;
  webhook_token: string;
  webhook_path: string;
  last_scrobble_at: string | null;
  created_at: string;
}

export interface ScrobbleEvent {
  id: number;
  server_type: string;
  event_name: string;
  title: string;
  tmdb_id: number | null;
  media_type: string | null;
  season_number: number | null;
  episode_number: number | null;
  status: string;
  received_at: string;
}

export interface CollectionPartItem {
  tmdb_id: number;
  title: string;
  poster_path: string | null;
  release_date: string | null;
  vote_average: number;
  in_library: boolean;
  library_status: string | null;
}

export interface MovieCollectionResponse {
  collection_id: number;
  name: string;
  parts: CollectionPartItem[];
}

export interface AdminUserSummary extends UserProfile {
  library_count: number;
  episode_log_count: number;
}

export function imageProxyUrl(
  path: string | null | undefined,
  size: "w185" | "w300" | "w342" | "w500" | "w780" | "w1280" | "original" = "w500"
): string | null {
  if (!path) return null;
  const clean = path.replace(/^\/+/, "");
  return `/api/images/${size}/${clean}`;
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function apiFetch<T>(url: string, init?: RequestInit): Promise<T> {
  const method = (init?.method || "GET").toUpperCase();
  const run = async (): Promise<T> => {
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
      throw new ApiError(detail, resp.status);
    }
    if (resp.status === 204) return undefined as T;
    return resp.json() as Promise<T>;
  };

  if (method === "GET") {
    return dedupeInflight(url, run);
  }
  return run();
}

async function apiFetchWithMeta<T>(
  url: string,
  etag?: string
): Promise<{ status: 200; data: T; etag?: string } | { status: 304 }> {
  return dedupeInflight(`${url}::${etag || ""}`, async () => {
    const headers: Record<string, string> = { "Content-Type": "application/json" };
    if (etag) headers["If-None-Match"] = etag;
    const resp = await fetch(url, { credentials: "include", headers });
    if (resp.status === 304) {
      return { status: 304 };
    }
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
    const data = (await resp.json()) as T;
    return { status: 200, data, etag: resp.headers.get("ETag") ?? undefined };
  });
}

async function cachedGet<T>(url: string, freshTtlMs = 20_000): Promise<T> {
  const revalidate = (etag?: string) => {
    void apiFetchWithMeta<T>(url, etag)
      .then((res) => {
        if (res.status === 304) {
          void touchCachedTimestamp(url);
        } else {
          void setCached(url, res.data, res.etag);
          window.dispatchEvent(
            new CustomEvent("tracktv:cache-updated", { detail: { url, data: res.data } })
          );
        }
      })
      .catch(() => {});
  };

  const mem = getMemCacheEntry<T>(url);
  if (mem !== null) {
    if (Date.now() - mem.updatedAt >= freshTtlMs) {
      revalidate(mem.etag);
    }
    return mem.data;
  }

  const idb = await getIdbCacheEntry<T>(url);
  if (idb !== null) {
    if (Date.now() - idb.updatedAt >= freshTtlMs) {
      revalidate(idb.etag);
    }
    return idb.data;
  }

  const res = await apiFetchWithMeta<T>(url);
  if (res.status === 304) {
    throw new Error("Unexpected 304 on cold fetch");
  }
  void setCached(url, res.data, res.etag);
  return res.data;
}

async function mutatingFetch<T>(
  url: string,
  init?: RequestInit,
  invalidatePrefixes: string | string[] = "/api/",
  stalePrefixes: string | string[] = []
): Promise<T> {
  const res = await apiFetch<T>(url, init);
  await invalidateCachePrefixes(invalidatePrefixes);
  await markCachePrefixesStale(stalePrefixes);
  return res;
}

async function queueableMutate<T>(
  url: string,
  method: string,
  body: unknown,
  invalidatePrefixes: string | string[] = "/api/",
  stalePrefixes: string | string[] = []
): Promise<T> {
  const serialized = JSON.stringify(body);
  try {
    const res = await apiFetch<T>(url, { method, body: serialized });
    await invalidateCachePrefixes(invalidatePrefixes);
    await markCachePrefixesStale(stalePrefixes);
    return res;
  } catch (err) {
    if (err instanceof TypeError || !navigator.onLine) {
      await enqueueOfflineMutation(url, method, serialized);
      window.dispatchEvent(new CustomEvent("tracktv:queue-changed"));
      return undefined as T;
    }
    throw err;
  }
}

export async function flushOfflineMutations(userId?: number): Promise<number> {
  if (!navigator.onLine) return 0;
  const items = await listOfflineMutations(userId);
  let flushed = 0;
  for (const item of items) {
    if (item.id === undefined) continue;
    try {
      await apiFetch(item.path, { method: item.method, body: item.body });
      await removeOfflineMutation(item.id);
      flushed++;
    } catch (err) {
      if (err instanceof TypeError) break; // Still offline
      // Drop permanently rejected mutations (4xx)
      await removeOfflineMutation(item.id);
    }
  }
  if (flushed > 0) {
    await invalidateCachePrefixes(["/api/tracking/", "/api/library", "/api/stats/", "/api/calendar"]);
  }
  return flushed;
}

export const api = {
  health: () => apiFetch<HealthResponse>("/api/health"),
  cacheStats: () => apiFetch<CacheStatsResponse>("/api/admin/cache-stats"),
  trending: (mediaType: "all" | "movie" | "tv" = "all", options?: { exclude_ids?: string; seed?: number }) => {
    const qs = new URLSearchParams({ media_type: mediaType, time_window: "week" });
    if (options?.exclude_ids) qs.set("exclude_ids", options.exclude_ids);
    if (options?.seed) qs.set("seed", String(options.seed));
    return cachedGet<TrendingResponse>(`/api/discover/trending?${qs.toString()}`, 300_000);
  },
  search: (q: string, localOnly = false) => {
    const url = `/api/search?q=${encodeURIComponent(q)}&local_only=${localOnly ? "true" : "false"}`;
    const trimmed = q.trim();
    if (!trimmed) return apiFetch<SearchResponse>(url);
    const mem = getMemCacheEntry<SearchResponse>(url);
    if (mem !== null && Date.now() - mem.updatedAt < 60_000) {
      return Promise.resolve(mem.data);
    }
    return apiFetch<SearchResponse>(url).then((res) => {
      setMemCached(url, res);
      return res;
    });
  },
  detail: (mediaType: MediaType, tmdbId: number, country: string) =>
    cachedGet<MediaDetail>(`/api/media/${mediaType}/${tmdbId}?country=${encodeURIComponent(country)}`, 1_800_000),
  season: (tmdbId: number, seasonNumber: number) =>
    cachedGet<SeasonDetailResponse>(`/api/media/tv/${tmdbId}/season/${seasonNumber}`, 3_600_000),
  person: (personId: number) => cachedGet<PersonDetail>(`/api/person/${personId}`, 7_200_000),
  library: () => cachedGet<LibraryEntry[]>("/api/library", 120_000),
  upsertLibrary: (body: {
    tmdb_id: number;
    media_type: MediaType;
    title?: string;
    poster_path?: string | null;
    status?: LibraryStatus;
    include_specials?: boolean;
    rating?: number;
    clear_rating?: boolean;
    reaction_tag?: ReactionTag;
    clear_reaction?: boolean;
    notes?: string;
  }) =>
    queueableMutate<LibraryEntry>(
      "/api/library",
      "POST",
      body,
      [
        "/api/library",
        "/api/tracking/shows/",
        "/api/stats/",
        "/api/recommendations",
        "/api/discover/",
        `/api/media/${body.media_type}/${body.tmdb_id}`,
      ],
      ["/api/tracking/up-next"]
    ),
  removeLibrary: (mediaType: MediaType, tmdbId: number) =>
    mutatingFetch<void>(`/api/library/${mediaType}/${tmdbId}`, { method: "DELETE" }, [
      "/api/library",
      "/api/tracking/",
      "/api/stats/",
      "/api/recommendations",
      "/api/discover/",
      `/api/media/${mediaType}/${tmdbId}`,
    ]),

  // Phase 2 Tracking, Up Next, Rewatches & Custom Lists
  upNext: () => cachedGet<UpNextQueueResponse>("/api/tracking/up-next", 60_000),
  showProgress: (tmdbId: number) => cachedGet<ShowProgressResponse>(`/api/tracking/shows/${tmdbId}/progress`, 60_000),
  watchEpisode: (body: {
    tmdb_id: number;
    season_number: number;
    episode_number: number;
    watched_at?: string;
    undated?: boolean;
    rating?: number;
    reaction_tag?: ReactionTag;
    favorite_character?: string;
    notes?: string;
    watched_with_user_ids?: number[];
  }) =>
    queueableMutate<ShowProgressResponse>(
      "/api/tracking/episodes/watch",
      "POST",
      body,
      ["/api/tracking/shows/", "/api/library", "/api/stats/", "/api/calendar", `/api/media/tv/${body.tmdb_id}`],
      ["/api/tracking/up-next"]
    ),
  unwatchEpisode: (tmdbId: number, seasonNumber: number, episodeNumber: number) =>
    mutatingFetch<ShowProgressResponse>(
      `/api/tracking/episodes/watch/${tmdbId}/${seasonNumber}/${episodeNumber}`,
      { method: "DELETE" },
      ["/api/tracking/", "/api/library", "/api/stats/", "/api/calendar", `/api/media/tv/${tmdbId}`]
    ),
  updateEpisodeLog: (body: {
    tmdb_id: number;
    season_number: number;
    episode_number: number;
    watched_at?: string;
    clear_watched_at?: boolean;
    rating?: number;
    clear_rating?: boolean;
    reaction_tag?: ReactionTag;
    clear_reaction?: boolean;
    favorite_character?: string;
    notes?: string;
  }) =>
    queueableMutate<EpisodeLog>("/api/tracking/episodes/log", "PATCH", body, [
      "/api/tracking/",
      "/api/stats/",
      `/api/media/tv/${body.tmdb_id}`,
    ]),
  markSeason: (
    tmdbId: number,
    seasonNumber: number,
    watched: boolean,
    opts?: { watched_at?: string; undated?: boolean }
  ) =>
    mutatingFetch<ShowProgressResponse>(
      "/api/tracking/episodes/mark-season",
      {
        method: "POST",
        body: JSON.stringify({ tmdb_id: tmdbId, season_number: seasonNumber, watched, ...(opts || {}) }),
      },
      ["/api/tracking/", "/api/library", "/api/stats/", "/api/calendar", `/api/media/tv/${tmdbId}`]
    ),
  markUpToHere: (
    tmdbId: number,
    seasonNumber: number,
    episodeNumber?: number,
    opts?: { watched_at?: string; undated?: boolean }
  ) =>
    mutatingFetch<ShowProgressResponse>(
      "/api/tracking/episodes/mark-up-to",
      {
        method: "POST",
        body: JSON.stringify({
          tmdb_id: tmdbId,
          season_number: seasonNumber,
          ...(episodeNumber !== undefined ? { episode_number: episodeNumber } : {}),
          ...(opts || {}),
        }),
      },
      ["/api/tracking/", "/api/library", "/api/stats/", "/api/calendar", `/api/media/tv/${tmdbId}`]
    ),
  rewatchCycles: (mediaType: MediaType, tmdbId: number) =>
    apiFetch<RewatchCycle[]>(`/api/tracking/rewatch/${mediaType}/${tmdbId}`),
  startRewatch: (mediaType: MediaType, tmdbId: number) =>
    mutatingFetch<RewatchCycle[]>(
      `/api/tracking/rewatch/${mediaType}/${tmdbId}/start`,
      { method: "POST" },
      ["/api/tracking/", "/api/library", "/api/stats/", `/api/media/${mediaType}/${tmdbId}`]
    ),
  completeRewatch: (
    mediaType: MediaType,
    tmdbId: number,
    body: { rating?: number; notes?: string; watched_with_user_ids?: number[] } = {}
  ) =>
    mutatingFetch<RewatchCycle[]>(
      `/api/tracking/rewatch/${mediaType}/${tmdbId}/complete`,
      {
        method: "POST",
        body: JSON.stringify(body),
      },
      ["/api/tracking/", "/api/library", "/api/stats/", `/api/media/${mediaType}/${tmdbId}`]
    ),
  householdNudges: () => apiFetch<HouseholdNudge[]>("/api/household/nudges"),
  createHouseholdNudge: (body: {
    recipient_id: number;
    tmdb_id: number;
    media_type: MediaType;
    title: string;
    poster_path?: string | null;
    is_mystery?: boolean;
    note?: string;
  }) => apiFetch<HouseholdNudge>("/api/household/nudges", { method: "POST", body: JSON.stringify(body) }),
  dismissHouseholdNudge: (nudgeId: number) =>
    apiFetch<void>(`/api/household/nudges/${nudgeId}/dismiss`, { method: "POST" }),
  streamingArrivals: () =>
    cachedGet<Array<{ tmdb_id: number; media_type: MediaType; providers: string[] }>>(
      "/api/library/streaming-arrivals",
      300_000
    ),
  starterDeck: () => apiFetch<StarterDeckItem[]>("/api/recommendations/starter-deck"),

  hiddenTitles: () => apiFetch<HiddenTitle[]>("/api/hidden"),
  hideTitle: (body: { tmdb_id: number; media_type: MediaType; title: string; poster_path?: string | null }) =>
    mutatingFetch<HiddenTitle>("/api/hidden", { method: "POST", body: JSON.stringify(body) }, [
      "/api/hidden",
      "/api/recommendations",
      "/api/discover/",
      `/api/media/${body.media_type}/${body.tmdb_id}`,
    ]),
  unhideTitle: (mediaType: MediaType, tmdbId: number) =>
    mutatingFetch<void>(`/api/hidden/${mediaType}/${tmdbId}`, { method: "DELETE" }, [
      "/api/hidden",
      "/api/recommendations",
      "/api/discover/",
      `/api/media/${mediaType}/${tmdbId}`,
    ]),

  lists: () => cachedGet<CustomList[]>("/api/lists", 180_000),
  createList: (body: { name: string; description?: string; is_shared?: boolean; rule?: SmartListRule | null }) =>
    mutatingFetch<CustomList>("/api/lists", { method: "POST", body: JSON.stringify(body) }, "/api/lists"),
  getList: (listId: number) => apiFetch<CustomListDetail>(`/api/lists/${listId}`),
  updateList: (
    listId: number,
    body: { name?: string; description?: string; is_shared?: boolean; rule?: SmartListRule | null }
  ) =>
    mutatingFetch<CustomList>(`/api/lists/${listId}`, { method: "PATCH", body: JSON.stringify(body) }, "/api/lists"),
  deleteList: (listId: number) =>
    mutatingFetch<void>(`/api/lists/${listId}`, { method: "DELETE" }, "/api/lists"),
  addToList: (listId: number, mediaType: MediaType, tmdbId: number) =>
    mutatingFetch<CustomListDetail>(
      `/api/lists/${listId}/items`,
      {
        method: "POST",
        body: JSON.stringify({ media_type: mediaType, tmdb_id: tmdbId }),
      },
      "/api/lists"
    ),
  removeFromList: (listId: number, mediaType: MediaType, tmdbId: number) =>
    mutatingFetch<CustomListDetail>(
      `/api/lists/${listId}/items/${mediaType}/${tmdbId}`,
      { method: "DELETE" },
      "/api/lists"
    ),

  // Auth & Profile
  setupStatus: () => apiFetch<{ needs_setup: boolean }>("/api/auth/setup-status"),
  initialSetup: (body: {
    username: string;
    display_name: string;
    password: string;
    preferred_country: string;
  }) =>
    apiFetch<{ user: UserProfile; access_token: string }>("/api/auth/setup", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  profiles: () => apiFetch<PublicProfile[]>("/api/auth/profiles"),
  me: () => apiFetch<UserProfile>("/api/auth/me"),
  login: (body: { username: string; password?: string }) =>
    apiFetch<{ user: UserProfile; access_token: string }>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  logout: async () => {
    await clearAllClientCache();
    await clearOfflineQueue();
    return apiFetch<void>("/api/auth/logout", { method: "POST" });
  },
  updateMe: (body: {
    display_name?: string;
    avatar_color?: string;
    preferred_country?: string;
    spoiler_shield?: boolean;
    current_password?: string;
    new_password?: string;
  }) => apiFetch<UserProfile>("/api/auth/me", { method: "PATCH", body: JSON.stringify(body) }),

  // Admin User Management
  adminUsers: () => apiFetch<AdminUserSummary[]>("/api/admin/users"),
  adminCreateUser: (body: {
    username: string;
    display_name: string;
    password: string;
    role: "admin" | "member";
    avatar_color: string;
    preferred_country: string;
    spoiler_shield: boolean;
  }) => apiFetch<AdminUserSummary>("/api/admin/users", { method: "POST", body: JSON.stringify(body) }),
  adminUpdateUser: (
    userId: number,
    body: {
      username?: string;
      display_name?: string;
      role?: "admin" | "member";
      is_active?: boolean;
      password?: string;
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
  adminSettings: () => apiFetch<AdminSettings>("/api/admin/settings"),
  adminUpdateSettings: (patch: Partial<AdminSettings> & { tmdb_api_key?: string }) =>
    apiFetch<AdminSettings>("/api/admin/settings", {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),
  runCacheGc: () =>
    apiFetch<{ swept: Record<string, number>; image_cache: CacheStatsResponse["image_cache"] }>(
      "/api/admin/cache-gc",
      { method: "POST" }
    ),
  clearServerCache: (scope: "images" | "all" = "images") =>
    apiFetch<{ scope: string; removed_images: number; cleared_rows: number; image_cache: CacheStatsResponse["image_cache"] }>(
      "/api/admin/cache-clear",
      { method: "POST", body: JSON.stringify({ scope }) }
    ),
  testTmdbKey: (tmdbApiKey?: string) =>
    apiFetch<{ ok: boolean; mode: string; status_code?: number; detail: string }>("/api/admin/tmdb/test", {
      method: "POST",
      body: JSON.stringify(tmdbApiKey ? { tmdb_api_key: tmdbApiKey } : {}),
    }),
  stopImpersonate: () =>
    apiFetch<{ user: UserProfile; access_token: string }>("/api/auth/stop-impersonate", {
      method: "POST",
    }),

  // Phase 3: Importers, Backups, IMDb Sync, Calendar, Webhooks & Stats
  importJobs: () => apiFetch<ImportJob[]>("/api/imports/jobs"),
  cancelImportJob: (jobId: number) =>
    apiFetch<ImportJob>(`/api/imports/jobs/${jobId}/cancel`, { method: "POST" }),
  previewImport: async (
    file: File,
    sourceFormat: ImportFormat
  ): Promise<{
    detected_format: string;
    total_items: number;
    already_in_library: number;
    sample: Array<{
      title: string;
      media_type: MediaType;
      year: number | null;
      status: string;
      rating: number | null;
      episode_count: number;
    }>;
  }> => {
    const form = new FormData();
    form.append("file", file);
    form.append("source_format", sourceFormat);
    const resp = await fetch("/api/imports/preview", {
      method: "POST",
      credentials: "include",
      body: form,
    });
    if (!resp.ok) {
      let detail = `HTTP ${resp.status}`;
      try {
        const err = await resp.json();
        if (err?.detail) detail = String(err.detail);
      } catch {
        // ignore
      }
      throw new Error(detail);
    }
    return resp.json();
  },
  uploadImport: async (file: File, sourceFormat: ImportFormat): Promise<ImportJob> => {
    const form = new FormData();
    form.append("file", file);
    form.append("source_format", sourceFormat);
    const resp = await fetch("/api/imports/upload", {
      method: "POST",
      credentials: "include",
      body: form,
    });
    if (!resp.ok) {
      let detail = `HTTP ${resp.status}`;
      try {
        const err = await resp.json();
        if (err?.detail) detail = String(err.detail);
      } catch {
        // ignore
      }
      throw new Error(detail);
    }
    return resp.json() as Promise<ImportJob>;
  },

  syncStatus: () => apiFetch<SyncStatusResponse>("/api/admin/sync/status"),
  triggerImdbSync: () => apiFetch<{ started: boolean }>("/api/admin/sync/imdb", { method: "POST" }),
  triggerTvChangesSync: () => apiFetch<Record<string, unknown>>("/api/admin/sync/tv-changes", { method: "POST" }),

  calendar: (start?: string, end?: string) => {
    const qs = new URLSearchParams();
    if (start) qs.set("start", start);
    if (end) qs.set("end", end);
    const q = qs.toString();
    return cachedGet<CalendarResponse>(`/api/calendar${q ? `?${q}` : ""}`, 300_000);
  },
  calendarToken: (rotate = false) =>
    apiFetch<CalendarTokenResponse>(`/api/calendar/token?rotate=${rotate ? "true" : "false"}`),
  notificationChannels: () => apiFetch<NotificationChannel[]>("/api/notifications/channels"),
  createNotificationChannel: (body: {
    provider: WebhookProvider;
    name: string;
    config: Record<string, unknown>;
    notify_episodes: boolean;
    notify_status_changes: boolean;
  }) =>
    apiFetch<NotificationChannel>("/api/notifications/channels", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  deleteNotificationChannel: (id: number) =>
    apiFetch<void>(`/api/notifications/channels/${id}`, { method: "DELETE" }),
  testNotificationChannel: (id: number) =>
    apiFetch<{ delivered: boolean }>(`/api/notifications/channels/${id}/test`, { method: "POST" }),

  statsOverview: (year?: number) =>
    cachedGet<StatsOverviewResponse>(`/api/stats/overview${year ? `?year=${year}` : ""}`, 300_000),

  // Phase 4: Local Hybrid Recommendations, Tonight's Pick & Watch-Together Blend
  recommendations: (params: {
    mode?: "for_you" | "tonight";
    media_type?: "all" | "movie" | "tv";
    max_runtime?: number;
    mood?: string;
    language?: string;
    min_rating?: number;
    exclude_genres?: string;
    from_watchlist?: boolean;
    exclude_ids?: string;
    seed?: number;
    steer?: "lighter" | "shorter" | "wildcard" | "switch_vibe";
    more_like?: string;
  } = {}) => {
    const qs = new URLSearchParams();
    if (params.mode) qs.set("mode", params.mode);
    if (params.media_type) qs.set("media_type", params.media_type);
    if (params.max_runtime) qs.set("max_runtime", String(params.max_runtime));
    if (params.mood) qs.set("mood", params.mood);
    if (params.language) qs.set("language", params.language);
    if (params.min_rating !== undefined) qs.set("min_rating", String(params.min_rating));
    if (params.exclude_genres) qs.set("exclude_genres", params.exclude_genres);
    if (params.from_watchlist) qs.set("from_watchlist", "true");
    if (params.exclude_ids) qs.set("exclude_ids", params.exclude_ids);
    if (params.seed) qs.set("seed", String(params.seed));
    if (params.steer) qs.set("steer", params.steer);
    if (params.more_like) qs.set("more_like", params.more_like);
    const q = qs.toString();
    return cachedGet<RecommendationsResponse>(`/api/recommendations${q ? `?${q}` : ""}`, 180_000);
  },
  recommendationBlend: (
    partnerUserId: number,
    mediaType: "all" | "movie" | "tv" = "all",
    maxRuntime?: number,
    includeWatchlist = true,
    options?: { exclude_ids?: string; seed?: number }
  ) => {
    const qs = new URLSearchParams({
      partner_user_id: String(partnerUserId),
      media_type: mediaType,
      include_watchlist: String(includeWatchlist),
    });
    if (maxRuntime) qs.set("max_runtime", String(maxRuntime));
    if (options?.exclude_ids) qs.set("exclude_ids", options.exclude_ids);
    if (options?.seed) qs.set("seed", String(options.seed));
    return cachedGet<RecommendationsResponse>(`/api/recommendations/blend?${qs.toString()}`, 180_000);
  },
  aiDeepCutCurator: () =>
    apiFetch<{ results: Array<{ tmdb_id: number; media_type: MediaType; title: string; poster_path: string | null; year: string | null; vote_average: number; reason: string }> }>(
      "/api/recommendations/ai-curator",
      { method: "POST" }
    ),

  // Phase 5 & v2.0: Media Server Scrobble, Pull Sync, *arr, Certs, Backups & Connectivity
  integrationTokens: () => apiFetch<MediaServerToken[]>("/api/integrations/tokens"),
  createIntegrationToken: (serverType: ServerType, name: string) =>
    apiFetch<MediaServerToken>("/api/integrations/tokens", {
      method: "POST",
      body: JSON.stringify({ server_type: serverType, name }),
    }),
  deleteIntegrationToken: (tokenId: number) =>
    apiFetch<void>(`/api/integrations/tokens/${tokenId}`, { method: "DELETE" }),
  scrobbleEvents: () => apiFetch<ScrobbleEvent[]>("/api/integrations/events"),
  movieCollection: (tmdbId: number) =>
    cachedGet<MovieCollectionResponse | null>(`/api/media/movie/${tmdbId}/collection`, 600_000),
  integrationsConfig: () => apiFetch<IntegrationsConfigView>("/api/integrations/config"),
  updateIntegrationsConfig: (body: Record<string, string | undefined>) =>
    mutatingFetch<IntegrationsConfigView>(
      "/api/integrations/config",
      {
        method: "PUT",
        body: JSON.stringify(body),
      },
      "/api/integrations"
    ),
  pullMediaSync: () => apiFetch<{ scanned: number; added: number }>("/api/integrations/pull-sync", { method: "POST" }),
  arrStatus: () =>
    cachedGet<{ configured: boolean; provider: string | null; ai_configured: boolean }>(
      "/api/integrations/arr-status",
      600_000
    ),
  requestMediaViaArr: (mediaType: MediaType, tmdbId: number, title: string) =>
    apiFetch<{ requested: boolean; provider: string }>("/api/integrations/request", {
      method: "POST",
      body: JSON.stringify({ media_type: mediaType, tmdb_id: tmdbId, title }),
    }),
  certInfo: () => apiFetch<CertStatus>("/api/certs/info"),
  certStatus: () => apiFetch<CertStatus>("/api/certs/status"),
  generateCerts: (hosts: string[], rotate_ca = false) =>
    apiFetch<CertStatus>("/api/certs/generate", {
      method: "POST",
      body: JSON.stringify({ hosts, rotate_ca }),
    }),
  rollingBackups: () => apiFetch<BackupFileSummary[]>("/api/admin/backups"),
  runRollingBackup: () => apiFetch<BackupFileSummary>("/api/admin/backups/run", { method: "POST" }),
  restoreRollingBackup: (filename: string) =>
    apiFetch<{ status: string; restored_from: string; pre_restore_snapshot: string }>("/api/admin/backups/restore", {
      method: "POST",
      body: JSON.stringify({ filename }),
    }),
  deleteRollingBackup: (filename: string) =>
    apiFetch<void>(`/api/admin/backups/${encodeURIComponent(filename)}`, { method: "DELETE" }),
  connectivity: () => apiFetch<{ wan_online: boolean; local_mode: boolean }>("/api/connectivity"),
  checkConnectivity: () => apiFetch<{ wan_online: boolean; local_mode: boolean }>("/api/connectivity/check", { method: "POST" }),
};

let prewarmStarted = false;

export async function prewarmPersistentCache(country = "IN"): Promise<void> {
  if (prewarmStarted || typeof window === "undefined" || !navigator.onLine) return;
  const conn = (navigator as Navigator & { connection?: { saveData?: boolean } }).connection;
  if (conn?.saveData) return;
  prewarmStarted = true;
  try {
    const now = new Date();
    const calStart = new Date(now.getFullYear(), now.getMonth(), 1);
    const calEnd = new Date(now.getFullYear(), now.getMonth() + 1, 0);
    const fmtDate = (d: Date) =>
      `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

    const [upNextRes, libRes] = await Promise.all([
      api.upNext().catch(() => null),
      api.library().catch(() => null),
      api.lists().catch(() => null),
      api.statsOverview().catch(() => null),
      api.calendar(fmtDate(calStart), fmtDate(calEnd)).catch(() => null),
    ]);
    const warmedUrls = new Set<string>();
    const warmImg = (url: string | null) => {
      if (!url || warmedUrls.has(url)) return;
      warmedUrls.add(url);
      void fetch(url, { credentials: "same-origin" }).catch(() => {});
    };

    const items = upNextRes?.items?.slice(0, 6) ?? [];
    for (const item of items) {
      void api.detail("tv", item.tmdb_id, country).catch(() => {});
      void api.showProgress(item.tmdb_id).catch(() => {});
      if (item.next_season) {
        void api.season(item.tmdb_id, item.next_season).catch(() => {});
      }
      warmImg(imageProxyUrl(item.poster_path, "w342"));
      warmImg(imageProxyUrl(item.next_episode_still, "w780"));
    }

    const priorityLib = (libRes ?? [])
      .filter((e) => e.status === "Watching" || e.status === "Plan to Watch")
      .slice(0, 40);
    for (const entry of priorityLib) {
      warmImg(imageProxyUrl(entry.poster_path, "w500"));
    }
  } catch {
    // Ignore background prewarm failures
  }
}

export { queueableMutate };
