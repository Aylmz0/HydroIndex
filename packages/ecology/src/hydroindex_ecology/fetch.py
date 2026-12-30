"""Polite, bounded GBIF occurrence fetch with raw hashes and no auto-publish.

Network access lives only in this module. It writes raw pages and a manifest;
every record still passes the offline importer and licence gate before it can
become evidence. A caller-supplied fetcher keeps tests deterministic.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlencode

from hydroindex_ecology.atomic import atomic_write_text
from hydroindex_ecology.provenance import LICENSE_POLICIES

Fetcher = Callable[[str], bytes]

_LICENSE_MAP = {
    "CC0": "CC0-1.0",
    "CC0_1.0": "CC0-1.0",
    "CC0_1_0": "CC0-1.0",
    "CC_BY": "CC-BY-4.0",
    "CC_BY_4.0": "CC-BY-4.0",
    "CC_BY_4_0": "CC-BY-4.0",
    "CC_BY_NC": "CC-BY-NC-4.0",
    "CC_BY_NC_4.0": "CC-BY-NC-4.0",
    "CC_BY_NC_4_0": "CC-BY-NC-4.0",
}
_LICENSE_URLS = {
    "creativecommons.org/publicdomain/zero/1.0": "CC0-1.0",
    "creativecommons.org/licenses/by/4.0": "CC-BY-4.0",
    "creativecommons.org/licenses/by-nc/4.0": "CC-BY-NC-4.0",
}
_TRANSIENT = {urllib.error.HTTPError}


@dataclass(frozen=True, slots=True, kw_only=True)
class FetchConfig:
    """Bounded polite-fetch settings."""

    country: str = "TR"
    limit: int = 100
    max_pages: int = 3
    offset_step: int = 100
    delay_seconds: float = 2.0
    max_retries: int = 3
    bbox: tuple[float, float, float, float] | None = None
    licenses: tuple[str, ...] = ()
    max_uncertainty_m: float | None = None

    def __post_init__(self) -> None:
        """Reject unbounded or aggressive settings."""
        if not 1 <= self.limit <= 300:
            raise ValueError("GBIF page limit must be between 1 and 300")
        if not 1 <= self.max_pages <= 20:
            raise ValueError("max_pages must be between 1 and 20")
        if self.delay_seconds < 2.0:
            raise ValueError("polite delay must be at least 2 seconds")
        if not 1 <= self.max_retries <= 5:
            raise ValueError("max_retries must be between 1 and 5")
        if self.max_uncertainty_m is not None and (
            not math.isfinite(self.max_uncertainty_m) or self.max_uncertainty_m <= 0
        ):
            raise ValueError("max_uncertainty_m must be positive")
        if self.bbox is not None:
            if len(self.bbox) != 4:
                raise ValueError("bbox must be (min_lon, min_lat, max_lon, max_lat)")
            min_lon, min_lat, max_lon, max_lat = self.bbox
            if not (-180.0 <= min_lon < max_lon <= 180.0):
                raise ValueError("bbox longitude bounds are invalid")
            if not (-90.0 <= min_lat < max_lat <= 90.0):
                raise ValueError("bbox latitude bounds are invalid")


@dataclass(frozen=True, slots=True, kw_only=True)
class FetchPage:
    """One raw response with its URL and digest."""

    url: str
    raw: bytes
    sha256: str
    results: tuple[Mapping[str, object], ...]

    @property
    def filename(self) -> str:
        """Return the deterministic raw-artifact filename for this page."""
        return f"raw-{self.sha256[:12]}.json"


def gbif_license(raw: object) -> str:
    """Map a GBIF licence token to the project's closed licence vocabulary."""
    if not isinstance(raw, str):
        return "UNKNOWN"
    value = raw.strip()
    if "://" in value:
        parsed = value.split("://", 1)[1].split("?", 1)[0].rstrip("/")
        for suffix, license_id in _LICENSE_URLS.items():
            if parsed == suffix or parsed.endswith("/legalcode") and parsed[:-10] == suffix:
                return license_id
        return "UNKNOWN"
    token = value.upper().replace("-", "_").replace(" ", "_")
    mapped = _LICENSE_MAP.get(token, "UNKNOWN")
    return mapped if mapped in LICENSE_POLICIES else "UNKNOWN"


def page_url(config: FetchConfig, offset: int) -> str:
    """Build a bounded GBIF occurrence-search URL."""
    params: list[tuple[str, object]] = [
        ("country", config.country),
        ("limit", config.limit),
        ("offset", offset),
        ("occurrenceStatus", "PRESENT"),
    ]
    if config.bbox is not None:
        min_lon, min_lat, max_lon, max_lat = config.bbox
        params.append(("decimalLongitude", f"{min_lon},{max_lon}"))
        params.append(("decimalLatitude", f"{min_lat},{max_lat}"))
    for lic in config.licenses:
        params.append(("license", lic))
    if config.max_uncertainty_m is not None:
        params.append(("coordinateUncertaintyInMeters", f"0,{int(config.max_uncertainty_m)}"))
    return f"https://api.gbif.org/v1/occurrence/search?{urlencode(params)}"


def fetch_pages(
    fetcher: Fetcher,
    *,
    config: FetchConfig,
    sleep: Callable[[float], None] = time.sleep,
    retriable: tuple[type[Exception], ...] = _TRANSIENT,
) -> Iterator[FetchPage]:
    """Yield bounded raw pages with retry and a polite inter-page delay."""
    for index in range(config.max_pages):
        url = page_url(config, index * config.offset_step)
        if index:
            sleep(config.delay_seconds)
        for attempt in range(config.max_retries):
            try:
                raw = fetcher(url)
            except retriable:
                if attempt == config.max_retries - 1:
                    raise
                sleep(config.delay_seconds * (attempt + 1))
                continue
            break
        payload = json.loads(raw)
        results = payload.get("results", [])
        if not isinstance(results, list):
            raise ValueError("GBIF response has no results list")
        rows = tuple(item for item in results if isinstance(item, Mapping))
        if len(rows) > config.limit:
            raise ValueError("GBIF response exceeds page limit")
        yield FetchPage(
            url=url,
            raw=raw,
            sha256=hashlib.sha256(raw).hexdigest(),
            results=rows,
        )
        if len(rows) < config.limit:
            return


def _canonical_payload(payload: object) -> str:
    """Return canonical JSON for deterministic manifest hashing."""
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def run_fetch(
    fetcher: Fetcher,
    output_dir: Path,
    *,
    config: FetchConfig,
    source_id: str = "gbif-occurrence-search",
    sleep: Callable[[float], None] = time.sleep,
    retrieved_at: str = "1970-01-01T00:00:00+00:00",
) -> dict:
    """Write raw pages atomically and return a deterministic fetch manifest."""
    output_dir.mkdir(parents=True, exist_ok=True)
    pages = list(fetch_pages(fetcher, config=config, sleep=sleep))
    artifacts: list[dict] = []
    licenses: dict[str, int] = {}
    raw_count = 0
    for page in pages:
        path = output_dir / page.filename
        atomic_write_text(path, page.raw.decode("utf-8"))
        for row in page.results:
            license_id = gbif_license(row.get("license"))
            licenses[license_id] = licenses.get(license_id, 0) + 1
        raw_count += len(page.results)
        artifacts.append(
            {
                "path": page.filename,
                "url": page.url,
                "sha256": page.sha256,
                "records": len(page.results),
            }
        )
    manifest = {
        "schema": "hydroindex-gbif-fetch-v1",
        "source_id": source_id,
        "country": config.country,
        "page_limit": config.limit,
        "max_pages": config.max_pages,
        "delay_seconds": config.delay_seconds,
        "max_retries": config.max_retries,
        "retrieved_at": retrieved_at,
        "raw_record_count": raw_count,
        "license_counts": dict(sorted(licenses.items())),
        "published_records": 0,
        "publication_note": "raw fetch only; importer and licence gate decide publication",
        "artifacts": artifacts,
    }
    manifest["manifest_hash_excluding_time"] = hashlib.sha256(
        _canonical_payload(
            {key: value for key, value in manifest.items() if key != "retrieved_at"}
        ).encode()
    ).hexdigest()
    atomic_write_text(
        output_dir / "fetch.manifest.json",
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    )
    return manifest


def http_fetcher() -> Fetcher:
    """Return a stdlib HTTPS fetcher with an explicit user agent."""

    def fetch(url: str) -> bytes:
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": "HydroIndex-ecology-research/0.1 (offline evidence import)",
                "Accept": "application/json",
            },
        )
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.read()

    return fetch


def main(argv: list[str] | None = None) -> None:
    """CLI for a small, polite GBIF raw fetch."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--max-pages", type=int, default=1)
    args = parser.parse_args(argv)
    config = FetchConfig(limit=args.limit, max_pages=args.max_pages)
    manifest = run_fetch(http_fetcher(), Path(args.output_dir), config=config)
    print(
        json.dumps(
            {"raw_records": manifest["raw_record_count"], "artifacts": len(manifest["artifacts"])},
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
