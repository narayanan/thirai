#!/usr/bin/env python3
"""
Thirai CLI — Tamil movie browser and downloader.

Usage:
    python cli.py                        # interactive menu
    python cli.py recent [--page N]      # browse recent Tamil movies
    python cli.py popular [--page N]     # browse popular Tamil movies
    python cli.py search TITLE           # search by title
    python cli.py download PAGE_URL      # download by direct movie page URL

All modes accept --output-dir PATH (default: ~/Movies/Thirai)
"""

import argparse
import os
import re
import sys

import requests

from core import SESSION, extract_video_url, fetch_movies_by_url, search_movie

LANG = "tamil"
DEFAULT_OUTPUT_DIR = os.path.expanduser("~/Movies/Thirai")
CHUNK_SIZE = 8192  # 8 KB


# ── URL builders ─────────────────────────────────────────────────────────────

def build_recent_url(page: int) -> str:
    return f"https://einthusan.tv/movie/results/?find=Recent&lang={LANG}&page={page}"


def build_popular_url(page: int) -> str:
    return f"https://einthusan.tv/movie/results/?find=Popularity&lang={LANG}&ptype=view&tp=alltime&page={page}"


# ── Display helpers ───────────────────────────────────────────────────────────

def display_movies(movies: list, offset: int = 0) -> None:
    """Print a numbered list of movies. Numbers start at offset+1."""
    for i, movie in enumerate(movies, start=offset + 1):
        print(f"  {i}. {movie['title']}")


def prompt_movie_selection(movies: list, offset: int = 0) -> dict | None:
    """
    Prompt the user to pick a movie by number.
    Returns the selected movie dict, or None if the user chose 0 (back/skip).
    """
    total = offset + len(movies)
    while True:
        try:
            raw = input(f"\nSelect a movie (1-{total}, 0 = skip / load more): ").strip()
            choice = int(raw)
        except (ValueError, EOFError):
            print("  Please enter a valid number.")
            continue

        if choice == 0:
            return None
        if offset + 1 <= choice <= total:
            return movies[choice - offset - 1]
        print(f"  Please enter a number between 0 and {total}.")


def prompt_load_more() -> bool:
    """Ask whether to load the next page. Returns True if yes."""
    try:
        answer = input("Load next page? [y/N]: ").strip().lower()
    except EOFError:
        return False
    return answer == 'y'


# ── Progress bar ──────────────────────────────────────────────────────────────

def render_progress_bar(downloaded: int, total: int | None, width: int = 40) -> str:
    """
    Return a single-line progress string for \\r overwriting.
    Known size:   "[████░░░░]  45.0%  350.1 MB / 700.0 MB"
    Unknown size: "Downloading...  12.3 MB received"
    """
    mb_done = downloaded / 1_048_576
    if total:
        mb_total = total / 1_048_576
        pct = downloaded / total
        filled = int(width * pct)
        bar = "\u2588" * filled + "\u2591" * (width - filled)
        return f"\r[{bar}] {pct:5.1%}  {mb_done:.1f} MB / {mb_total:.1f} MB"
    return f"\rDownloading...  {mb_done:.1f} MB received"


# ── Download logic ────────────────────────────────────────────────────────────

def safe_filename(title: str) -> str:
    """Convert a movie title to a safe .mp4 filename."""
    name = re.sub(r'[/\\:*?"<>|]', '', title)
    name = name.strip().replace(' ', '_').lower()
    if not name:
        name = "untitled"
    return name + ".mp4"


def resolve_output_path(title: str, output_dir: str) -> str:
    """
    Build the full output path. Creates output_dir if needed.
    If the file already exists, prompts to overwrite or auto-suffixes (_1, _2...).
    """
    os.makedirs(output_dir, exist_ok=True)
    base = safe_filename(title)
    path = os.path.join(output_dir, base)

    if not os.path.exists(path):
        return path

    try:
        answer = input(f"File already exists: {path}\nOverwrite? [y/N]: ").strip().lower()
    except EOFError:
        answer = 'n'

    if answer == 'y':
        return path

    # Auto-suffix
    stem, ext = os.path.splitext(base)
    counter = 1
    while True:
        candidate = os.path.join(output_dir, f"{stem}_{counter}{ext}")
        if not os.path.exists(candidate):
            return candidate
        counter += 1


def download_movie(page_url: str, title: str, output_dir: str = DEFAULT_OUTPUT_DIR) -> None:
    """
    Fetch the video URL from the movie page and stream-download it with a
    progress bar. Raises RuntimeError if the video URL cannot be extracted.
    """
    print(f"\nFetching video URL for \"{title}\"...")
    video_url = extract_video_url(page_url)
    if not video_url:
        raise RuntimeError("Could not extract video URL for this movie.")

    out_path = resolve_output_path(title, output_dir)
    print(f"Saving to: {out_path}\n")

    try:
        with SESSION.get(
            video_url,
            stream=True,
            timeout=30,
            headers={"Referer": "https://einthusan.tv/"}
        ) as r:
            r.raise_for_status()
            total = int(r.headers.get("Content-Length", 0)) or None
            downloaded = 0
            with open(out_path, "wb") as f:
                for chunk in r.iter_content(chunk_size=CHUNK_SIZE):
                    if chunk:
                        f.write(chunk)
                        downloaded += len(chunk)
                        sys.stdout.write(render_progress_bar(downloaded, total))
                        sys.stdout.flush()
    except requests.RequestException as e:
        sys.stdout.write("\n")
        # Clean up partial file
        if os.path.exists(out_path):
            os.remove(out_path)
        raise RuntimeError(f"Download failed: {e}") from e

    sys.stdout.write("\n")
    print(f"Done! Saved: {out_path}")


# ── Browse flows ──────────────────────────────────────────────────────────────

def browse_paginated(url_builder, output_dir: str, start_page: int = 1) -> None:
    """
    Generic paginated browse loop for recent and popular modes.
    Accumulates movies across pages with contiguous numbering.
    """
    page = start_page
    all_movies: list = []

    while True:
        print(f"\nFetching Tamil movies (page {page})...")
        movies = fetch_movies_by_url(url_builder(page))

        if not movies:
            if not all_movies:
                print("No movies found.")
            else:
                print("No more movies.")
            return

        display_movies(movies, offset=len(all_movies))
        all_movies.extend(movies)

        selected = prompt_movie_selection(all_movies, offset=0)
        if selected:
            try:
                download_movie(selected['page_url'], selected['title'], output_dir)
            except RuntimeError as e:
                print(f"  Error: {e}")
            return

        # User chose 0 — offer next page
        if not prompt_load_more():
            return
        page += 1


def browse_recent(output_dir: str, start_page: int = 1) -> None:
    browse_paginated(build_recent_url, output_dir, start_page)


def browse_popular(output_dir: str, start_page: int = 1) -> None:
    browse_paginated(build_popular_url, output_dir, start_page)


def do_search(query: str, output_dir: str) -> None:
    """Search Tamil movies and offer download of a selected result."""
    print(f"\nSearching Tamil movies for \"{query}\"...")
    movies = search_movie(LANG, query)

    if not movies:
        print("No results found.")
        return

    display_movies(movies)
    selected = prompt_movie_selection(movies)
    if not selected:
        return

    try:
        download_movie(selected['page_url'], selected['title'], output_dir)
    except RuntimeError as e:
        print(f"  Error: {e}")


# ── Interactive menu ──────────────────────────────────────────────────────────

def interactive_menu(output_dir: str) -> None:
    """Top-level interactive loop."""
    print("\nThirai — Tamil Movie Browser")
    print("─" * 30)

    while True:
        print("\n1. Browse Recent")
        print("2. Browse Popular")
        print("3. Search")
        print("4. Quit")

        try:
            choice = input("\nChoice: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye!")
            return

        if choice == '1':
            browse_recent(output_dir)
        elif choice == '2':
            browse_popular(output_dir)
        elif choice == '3':
            try:
                query = input("Search: ").strip()
            except (EOFError, KeyboardInterrupt):
                continue
            if query:
                do_search(query, output_dir)
        elif choice == '4':
            print("Goodbye!")
            return
        else:
            print("  Please enter 1, 2, 3, or 4.")


# ── Argparse entrypoint ───────────────────────────────────────────────────────

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cli.py",
        description="Thirai — Tamil movie browser and downloader",
    )
    parser.add_argument(
        "--output-dir",
        default=DEFAULT_OUTPUT_DIR,
        metavar="PATH",
        help=f"Directory to save downloaded movies (default: {DEFAULT_OUTPUT_DIR})",
    )

    subparsers = parser.add_subparsers(dest="command")

    recent_p = subparsers.add_parser("recent", help="Browse recent Tamil movies")
    recent_p.add_argument("--page", type=int, default=1, metavar="N", help="Starting page number")

    popular_p = subparsers.add_parser("popular", help="Browse popular Tamil movies")
    popular_p.add_argument("--page", type=int, default=1, metavar="N", help="Starting page number")

    search_p = subparsers.add_parser("search", help="Search Tamil movies by title")
    search_p.add_argument("title", help="Search query")

    download_p = subparsers.add_parser("download", help="Download by movie page URL")
    download_p.add_argument("url", help="Einthusan movie page URL")
    download_p.add_argument("--title", default="movie", help="Movie title for the filename")

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    output_dir = args.output_dir

    if args.command is None:
        interactive_menu(output_dir)
    elif args.command == "recent":
        browse_recent(output_dir, start_page=args.page)
    elif args.command == "popular":
        browse_popular(output_dir, start_page=args.page)
    elif args.command == "search":
        do_search(args.title, output_dir)
    elif args.command == "download":
        try:
            download_movie(args.url, args.title, output_dir)
        except RuntimeError as e:
            print(f"Error: {e}")
            sys.exit(1)


if __name__ == "__main__":
    main()
