"""TickTick API integration for reading list and focus tracking.

Uses TickTick's Open API (OAuth2) to retrieve tasks tagged 'Reading'
and focus session data.

Setup: Run `ai-secretary ticktick setup` to configure OAuth credentials.
"""
from __future__ import annotations

import json
import webbrowser
from datetime import datetime, timezone, timedelta
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlencode, urlparse, parse_qs

import urllib.request
import urllib.error

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
TICKTICK_CONFIG_PATH = _PROJECT_ROOT / ".env" / "ticktick.json"

BASE_URL = "https://api.ticktick.com/open/v1"
AUTH_URL = "https://ticktick.com/oauth/authorize"
TOKEN_URL = "https://ticktick.com/oauth/token"
REDIRECT_URI = "http://localhost:18321/callback"
SCOPES = "tasks:read tasks:write"


def _load_config() -> dict:
    if TICKTICK_CONFIG_PATH.exists():
        try:
            return json.loads(TICKTICK_CONFIG_PATH.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            pass
    return {}


def _save_config(config: dict) -> None:
    TICKTICK_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    TICKTICK_CONFIG_PATH.write_text(
        json.dumps(config, indent=2), encoding="utf-8",
    )


def is_configured() -> bool:
    """Check if TickTick OAuth is configured with a valid access token."""
    config = _load_config()
    return bool(config.get("access_token"))


def setup_oauth(client_id: str, client_secret: str) -> bool:
    """Run OAuth2 authorization code flow.

    Opens browser for user authorization, listens on localhost for callback,
    exchanges code for access token, saves to config.

    Returns True if successful.
    """
    import base64

    # Step 1: Build auth URL and open browser
    params = {
        "client_id": client_id,
        "scope": SCOPES,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "state": "ai-secretary-setup",
    }
    auth_url = f"{AUTH_URL}?{urlencode(params)}"

    print(f"Opening browser for TickTick authorization...")
    print(f"If browser doesn't open, visit: {auth_url}")
    webbrowser.open(auth_url)

    # Step 2: Listen for callback
    auth_code = None

    class CallbackHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            nonlocal auth_code
            query = parse_qs(urlparse(self.path).query)
            auth_code = query.get("code", [None])[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<h1>Authorization successful!</h1><p>You can close this tab.</p>")

        def log_message(self, format, *args):
            pass  # Suppress server logs

    server = HTTPServer(("localhost", 18321), CallbackHandler)
    server.timeout = 120  # 2 minute timeout
    server.handle_request()

    if not auth_code:
        print("Error: No authorization code received.")
        return False

    # Step 3: Exchange code for access token
    credentials = base64.b64encode(
        f"{client_id}:{client_secret}".encode()
    ).decode()

    token_data = urlencode({
        "code": auth_code,
        "grant_type": "authorization_code",
        "redirect_uri": REDIRECT_URI,
    }).encode()

    req = urllib.request.Request(
        TOKEN_URL,
        data=token_data,
        headers={
            "Authorization": f"Basic {credentials}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            token_resp = json.loads(resp.read().decode())
    except urllib.error.URLError as e:
        print(f"Error exchanging code for token: {e}")
        return False

    # Save config
    config = {
        "client_id": client_id,
        "client_secret": client_secret,
        "access_token": token_resp.get("access_token", ""),
        "token_type": token_resp.get("token_type", "bearer"),
    }
    _save_config(config)
    return True


def _api_get(endpoint: str) -> dict | list | None:
    """Make an authenticated GET request to TickTick API."""
    config = _load_config()
    token = config.get("access_token")
    if not token:
        return None

    url = f"{BASE_URL}{endpoint}"
    req = urllib.request.Request(
        url,
        headers={"Authorization": f"Bearer {token}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.URLError:
        return None


def _get_inbox_id() -> str | None:
    """Return the Inbox project ID, auto-discovering if needed.

    The TickTick Open API ``GET /project`` does not list the Inbox.
    The inbox ID (format ``inbox<user_id>``) is cached in
    ``.env/ticktick.json`` under the ``inbox_id`` key.

    On first call, attempts auto-discovery by probing the API with
    candidate IDs derived from existing project metadata.
    """
    config = _load_config()
    inbox_id = config.get("inbox_id", "")
    if inbox_id:
        return inbox_id

    # Auto-discover: the inbox ID is "inbox" + a numeric user ID.
    # Try extracting candidate IDs from the project list response
    # and probing the API.
    projects = _api_get("/project")
    if not isinstance(projects, list) or not projects:
        return None

    # Collect unique numeric suffixes from sortOrder fields
    # (sortOrder often encodes the user ID in high bits)
    candidates: set[str] = set()
    for p in projects:
        sort_order = p.get("sortOrder", 0)
        if isinstance(sort_order, (int, float)) and sort_order != 0:
            # Extract potential user ID from high bits
            candidate = abs(int(sort_order)) >> 32
            if candidate > 0:
                candidates.add(f"inbox{candidate}")

    # Try each candidate
    for candidate in candidates:
        result = _api_get(f"/project/{candidate}/data")
        if isinstance(result, dict) and "tasks" in result:
            config["inbox_id"] = candidate
            _save_config(config)
            return candidate

    return None


def set_inbox_id(inbox_id: str) -> None:
    """Persist the Inbox project ID to config."""
    config = _load_config()
    config["inbox_id"] = inbox_id
    _save_config(config)


def get_all_projects() -> list[dict]:
    """Get all TickTick projects, including the Inbox."""
    result = _api_get("/project")
    projects = result if isinstance(result, list) else []

    # The Open API omits the Inbox — add it if configured
    inbox_id = _get_inbox_id()
    if inbox_id:
        existing_ids = {p["id"] for p in projects}
        if inbox_id not in existing_ids:
            projects.insert(0, {"id": inbox_id, "name": "Inbox"})

    return projects


def get_project_tasks(project_id: str) -> list[dict]:
    """Get all tasks in a project."""
    result = _api_get(f"/project/{project_id}/data")
    if isinstance(result, dict):
        return result.get("tasks", [])
    return []


def get_tasks_by_tag(tag: str = "Reading") -> list[dict]:
    """Get all uncompleted tasks with a specific tag.

    TickTick API doesn't support tag filtering directly, so we
    fetch all projects and filter tasks locally.

    Returns list of task dicts with: title, content, tags, dueDate, priority, projectName.
    """
    projects = get_all_projects()
    if not projects:
        return []

    project_names = {p["id"]: p.get("name", "") for p in projects}
    matching_tasks = []

    for project in projects:
        tasks = get_project_tasks(project["id"])
        for task in tasks:
            task_tags = task.get("tags", []) or []
            # Case-insensitive tag match
            if any(t.lower() == tag.lower() for t in task_tags):
                # Only uncompleted tasks (status 0 = normal/uncompleted)
                if task.get("status", 0) == 0:
                    # Extract checklist items (subtasks) — these often contain the actual paper names
                    items = task.get("items", []) or []
                    unchecked_items = [
                        item.get("title", "")
                        for item in items
                        if item.get("status", 0) == 0 and item.get("title")
                    ]
                    matching_tasks.append({
                        "title": task.get("title", ""),
                        "content": task.get("content", ""),
                        "items": unchecked_items,
                        "tags": task_tags,
                        "due_date": task.get("dueDate", ""),
                        "priority": task.get("priority", 0),
                        "project": project_names.get(task.get("projectId", ""), ""),
                    })

    # Sort by priority (higher first: 5=high, 3=medium, 1=low, 0=none)
    matching_tasks.sort(key=lambda t: t["priority"], reverse=True)
    return matching_tasks


# ---------------------------------------------------------------------------
# Write helpers
# ---------------------------------------------------------------------------


def _api_post(endpoint: str, data: dict) -> dict | list | None:
    """Make an authenticated POST request with a JSON body to TickTick API."""
    config = _load_config()
    token = config.get("access_token")
    if not token:
        return None

    url = f"{BASE_URL}{endpoint}"
    body = json.dumps(data).encode()
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read().decode()
            return json.loads(raw) if raw.strip() else {}
    except urllib.error.URLError:
        return None


def _api_delete(endpoint: str) -> bool:
    """Make an authenticated DELETE request to TickTick API."""
    config = _load_config()
    token = config.get("access_token")
    if not token:
        return False

    url = f"{BASE_URL}{endpoint}"
    req = urllib.request.Request(
        url,
        headers={"Authorization": f"Bearer {token}"},
        method="DELETE",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status < 300
    except urllib.error.URLError:
        return False


# ---------------------------------------------------------------------------
# Task CRUD
# ---------------------------------------------------------------------------


def create_task(
    title: str,
    project_id: str | None = None,
    tags: list[str] | None = None,
    due_date: str | None = None,
    content: str | None = None,
    priority: int = 0,
) -> dict | None:
    """Create a single task in TickTick.

    Args:
        title: Task title (required).
        project_id: TickTick project ID. If None, goes to inbox.
        tags: List of tag names to apply.
        due_date: Due date in ISO format (e.g. '2026-03-15T00:00:00+0000').
        content: Task notes/description.
        priority: 0=none, 1=low, 3=medium, 5=high.

    Returns the created task dict or None on error.
    """
    body: dict = {"title": title, "priority": priority}
    if project_id is not None:
        body["projectId"] = project_id
    if tags is not None:
        body["tags"] = tags
    if due_date is not None:
        body["dueDate"] = due_date
    if content is not None:
        body["content"] = content

    result = _api_post("/task", body)
    return result if isinstance(result, dict) else None


def complete_task(project_id: str, task_id: str) -> bool:
    """Mark a task as complete.

    Returns True on success.
    """
    return _api_post(f"/project/{project_id}/task/{task_id}/complete", {}) is not None


def delete_task(project_id: str, task_id: str) -> bool:
    """Delete a task (move to trash).

    Returns True on success.
    """
    return _api_delete(f"/project/{project_id}/task/{task_id}")


# ---------------------------------------------------------------------------
# Bulk query helpers
# ---------------------------------------------------------------------------


def get_all_tasks(include_completed: bool = False) -> list[dict]:
    """Get all tasks across all projects.

    Args:
        include_completed: If True, include completed (status=2) tasks.

    Returns list of task dicts with added "project_name" field,
    sorted by priority (desc) then dueDate (asc).
    """
    projects = get_all_projects()
    if not projects:
        return []

    project_names = {p["id"]: p.get("name", "") for p in projects}
    all_tasks: list[dict] = []

    for project in projects:
        for task in get_project_tasks(project["id"]):
            if not include_completed and task.get("status", 0) != 0:
                continue
            task = dict(task)  # shallow copy to add project_name
            task["project_name"] = project_names.get(task.get("projectId", ""), "")
            all_tasks.append(task)

    all_tasks.sort(
        key=lambda t: (-(t.get("priority") or 0), t.get("dueDate") or "9999"),
    )
    return all_tasks


def _parse_ticktick_date(date_str: str) -> datetime | None:
    """Parse TickTick date string to datetime.

    TickTick uses formats like '2026-03-15T00:00:00.000+0000'.
    """
    if not date_str:
        return None
    try:
        # Normalise timezone offset: +0000 → +00:00
        normalised = date_str
        if len(date_str) > 5 and date_str[-5] in ("+", "-") and ":" not in date_str[-5:]:
            normalised = date_str[:-2] + ":" + date_str[-2:]
        return datetime.fromisoformat(normalised)
    except ValueError:
        try:
            return datetime.strptime(date_str[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except ValueError:
            return None


def get_tasks_due_today() -> list[dict]:
    """Get all active tasks due today."""
    today_str = datetime.now(tz=timezone.utc).strftime("%Y-%m-%d")
    result: list[dict] = []
    for task in get_all_tasks():
        due = task.get("dueDate", "")
        if due and due.startswith(today_str):
            result.append(task)
    return result


def get_overdue_tasks() -> list[dict]:
    """Get all active tasks that are past their due date."""
    today_str = datetime.now(tz=timezone.utc).strftime("%Y-%m-%d")
    result: list[dict] = []
    for task in get_all_tasks():
        due = task.get("dueDate", "")
        if not due:
            continue
        dt = _parse_ticktick_date(due)
        if dt and dt.strftime("%Y-%m-%d") < today_str:
            result.append(task)
    return result


def get_completed_tasks(
    days: int = 7,
    start_date: str | None = None,
    end_date: str | None = None,
) -> list[dict]:
    """Get tasks completed within a date range.

    Uses ``POST /task/completed`` with a JSON body containing ``from``/``to``
    date range.  The ``/project/{id}/data`` endpoint only returns active tasks.

    Args:
        days: Look-back window in days (fallback if start_date/end_date not given).
        start_date: Explicit start as ``YYYY-MM-DD`` (inclusive).
        end_date: Explicit end as ``YYYY-MM-DD`` (inclusive, end-of-day).
    """
    if start_date and end_date:
        from_str = f"{start_date}T00:00:00.000+0000"
        to_str = f"{end_date}T23:59:59.000+0000"
    else:
        now = datetime.now(tz=timezone.utc)
        cutoff = now - timedelta(days=days)
        from_str = cutoff.strftime("%Y-%m-%dT%H:%M:%S.000+0000")
        to_str = now.strftime("%Y-%m-%dT%H:%M:%S.000+0000")

    data = _api_post("/task/completed", {"from": from_str, "to": to_str})
    if not data or not isinstance(data, list):
        return []

    # The Open API /task/completed endpoint ignores from/to and returns
    # the full completed-task history, so filter client-side by completedTime.
    # completedTime is ISO-8601 UTC; from_str/to_str are lexicographically
    # comparable prefixes of the same format.
    filtered = [
        t for t in data
        if from_str <= (t.get("completedTime") or "") <= to_str
    ]

    projects = get_all_projects()
    project_names = {p["id"]: p.get("name", "") for p in projects}

    for task in filtered:
        task["project_name"] = project_names.get(
            task.get("projectId", ""), "",
        )

    filtered.sort(key=lambda t: t.get("completedTime", ""), reverse=True)
    return filtered


def search_tasks_local(query: str) -> list[dict]:
    """Search all active tasks by case-insensitive substring match on title or content."""
    q = query.lower()
    return [
        t for t in get_all_tasks()
        if q in (t.get("title") or "").lower() or q in (t.get("content") or "").lower()
    ]


# ---------------------------------------------------------------------------
# Reading-list sync
# ---------------------------------------------------------------------------


def find_task_by_title(title_query: str) -> dict | None:
    """Find the first active task whose title contains the query (case-insensitive).

    Returns the task dict or None.
    """
    q = title_query.lower()
    for task in get_all_tasks():
        if q in (task.get("title") or "").lower():
            return task
    return None


def sync_reading_list_to_ticktick(
    reading_items: list[dict],
    project_id: str | None = None,
) -> dict:
    """Sync reading list items to TickTick tasks.

    Args:
        reading_items: List of dicts with "title", "checked", "category" keys
            (from interests.get_current_reading_list).
        project_id: Optional TickTick project ID. If None, tasks go to inbox.

    Returns dict: {"created": N, "skipped": N, "already_exists": N}
    """
    existing_titles = [(t.get("title") or "").lower() for t in get_all_tasks()]
    created = skipped = already_exists = 0

    for item in reading_items:
        if item.get("checked"):
            skipped += 1
            continue
        title = item.get("title", "").strip()
        if not title:
            skipped += 1
            continue

        tl = title.lower()
        if any(tl in et or et in tl for et in existing_titles):
            already_exists += 1
            continue

        category = item.get("category", "")
        tags = ["Reading"] + ([category] if category else [])
        task = create_task(
            title=title,
            project_id=project_id,
            tags=tags,
            content=f"Category: {category}" if category else None,
        )
        if task:
            created += 1
            existing_titles.append(tl)
        else:
            skipped += 1

    return {"created": created, "skipped": skipped, "already_exists": already_exists}


# ---------------------------------------------------------------------------
# Focus / Pomo data (V2 API via ticktick-sdk)
# ---------------------------------------------------------------------------


_V2_SESSION_PATH = _PROJECT_ROOT / ".env" / "ticktick_v2_session.json"


def _v2_login(username: str, password: str) -> dict | None:
    """Authenticate with TickTick V2 API and return session cookies.

    Uses ``httpx`` (matching the ticktick-sdk approach) with a proper device
    ID format.  Caches the session token to avoid repeated logins.
    Returns dict of cookies on success, ``None`` on failure.
    """
    # Try cached session first
    cached = _v2_load_session()
    if cached:
        return cached

    import sys

    try:
        import httpx
    except ImportError:
        print("Warning: httpx not installed, cannot fetch focus data", file=sys.stderr)
        return None

    # Generate a MongoDB-style ObjectId (24 hex chars) as device ID.
    # Must be a proper ObjectId format — TickTick rejects other formats.
    import os as _os
    import time
    timestamp = int(time.time()).to_bytes(4, "big")
    random_bytes = _os.urandom(5)
    counter = _os.urandom(3)
    device_id = (timestamp + random_bytes + counter).hex()

    url = "https://api.ticktick.com/api/v2/user/signon"
    headers = {
        "User-Agent": "Mozilla/5.0 (rv:145.0) Firefox/145.0",
        "X-Device": json.dumps({
            "platform": "web",
            "version": 6430,
            "id": device_id,
        }),
    }

    try:
        with httpx.Client(timeout=15) as client:
            response = client.post(
                url,
                params={"wc": "true", "remember": "true"},
                json={"username": username, "password": password},
                headers=headers,
            )

        if not response.is_success:
            try:
                err = response.json()
                msg = err.get("errorMessage", response.text)
            except Exception:
                msg = response.text
            print(f"Warning: TickTick V2 login failed (HTTP {response.status_code}): {msg}", file=sys.stderr)
            return None

        data = response.json()
        cookies = {c.name: c.value for c in response.cookies.jar}
        if data.get("token"):
            cookies["t"] = data["token"]
        if cookies:
            _v2_save_session(cookies)
        return cookies if cookies else None

    except Exception as exc:
        print(f"Warning: TickTick V2 login error: {exc}", file=sys.stderr)
        return None


def _v2_load_session() -> dict | None:
    """Load cached V2 session if it exists and is not expired (24h TTL)."""
    if not _V2_SESSION_PATH.exists():
        return None
    try:
        data = json.loads(_V2_SESSION_PATH.read_text(encoding="utf-8"))
        saved_at = data.get("saved_at", "")
        cookies = data.get("cookies", {})
        if not cookies:
            return None
        # Check TTL (24 hours)
        from datetime import timezone as tz
        saved_dt = datetime.fromisoformat(saved_at)
        if datetime.now(tz.utc) - saved_dt.replace(tzinfo=tz.utc) > timedelta(hours=24):
            _V2_SESSION_PATH.unlink(missing_ok=True)
            return None
        return cookies
    except (OSError, json.JSONDecodeError, ValueError):
        return None


def _v2_save_session(cookies: dict) -> None:
    """Save V2 session cookies to cache file."""
    try:
        from datetime import timezone as tz
        data = {
            "cookies": cookies,
            "saved_at": datetime.now(tz.utc).isoformat(),
        }
        _V2_SESSION_PATH.parent.mkdir(parents=True, exist_ok=True)
        _V2_SESSION_PATH.write_text(
            json.dumps(data, indent=2), encoding="utf-8",
        )
    except OSError:
        pass


def _v2_get(endpoint: str, cookies: dict) -> list | dict | None:
    """Make a GET request to the TickTick V2 API with session cookies."""
    import sys

    try:
        import httpx
    except ImportError:
        return None

    url = f"https://api.ticktick.com/api/v2{endpoint}"
    httpx_cookies = httpx.Cookies(cookies)

    try:
        with httpx.Client(timeout=15) as client:
            response = client.get(
                url,
                cookies=httpx_cookies,
                headers={"User-Agent": "Mozilla/5.0 (rv:145.0) Firefox/145.0"},
            )
        if response.status_code in (401, 403):
            # Session expired — clear cache so next call re-authenticates
            _V2_SESSION_PATH.unlink(missing_ok=True)
            return None
        if not response.is_success:
            return None
        return response.json()
    except Exception as exc:
        print(f"Warning: V2 API GET {endpoint} failed: {exc}", file=sys.stderr)
        return None


_FOCUS_CACHE_DIR = _PROJECT_ROOT / ".env" / "focus_cache"


def _focus_cache_path(days: int, start_date: str | None = None, end_date: str | None = None) -> Path:
    """Return the cache file path for a given date range or days."""
    if start_date and end_date:
        return _FOCUS_CACHE_DIR / f"focus_{start_date}_{end_date}.json"
    return _FOCUS_CACHE_DIR / f"focus_{days}d.json"


def _save_focus_cache(days: int, data: dict, start_date: str | None = None, end_date: str | None = None) -> None:
    """Save focus data to cache with timestamp."""
    try:
        _FOCUS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        from datetime import timezone as tz
        cache = {"fetched_at": datetime.now(tz.utc).isoformat(), "data": data}
        _focus_cache_path(days, start_date=start_date, end_date=end_date).write_text(
            json.dumps(cache, indent=2, ensure_ascii=False), encoding="utf-8",
        )
    except OSError:
        pass


def _load_focus_cache(days: int, max_age_hours: int = 6, start_date: str | None = None, end_date: str | None = None) -> dict | None:
    """Load focus data from cache if fresh enough."""
    path = _focus_cache_path(days, start_date=start_date, end_date=end_date)
    if not path.exists():
        return None
    try:
        cache = json.loads(path.read_text(encoding="utf-8"))
        from datetime import timezone as tz
        fetched = datetime.fromisoformat(cache["fetched_at"])
        age = datetime.now(tz.utc) - fetched.replace(tzinfo=tz.utc)
        if age > timedelta(hours=max_age_hours):
            return None
        return cache.get("data")
    except (OSError, json.JSONDecodeError, ValueError, KeyError):
        return None


def get_focus_data(
    days: int = 7,
    start_date: str | None = None,
    end_date: str | None = None,
    force_refresh: bool = False,
) -> dict:
    """Get focus/pomo data from TickTick V2 API.

    Args:
        days: Fallback lookback window if start_date/end_date not provided.
        start_date: Start date as YYYYMMDD string (inclusive).
        end_date: End date as YYYYMMDD string (inclusive).
        force_refresh: When True, bypass the cache and hit the API. Use for
            end-of-period report generation where the cache may have been
            populated before the period actually ended.

    Requires 'username' and 'password' fields in ticktick.json config.
    Uses direct HTTP calls to V2 API (no external dependencies).
    Caches results for 6 hours to avoid repeated API calls and rate limits.

    Returns:
        Dict with:
            available: bool
            total_minutes: int
            daily: list of {day: str, duration: int}
            by_tag: dict of {tag: minutes}
            by_project: dict of {project: minutes}
            by_task: dict of {task: minutes}
    """
    empty: dict = {
        "available": False, "total_minutes": 0,
        "daily": [], "by_tag": {}, "by_project": {}, "by_task": {},
    }

    # Try cache first (unless caller explicitly wants a fresh fetch)
    if not force_refresh:
        cached = _load_focus_cache(days, start_date=start_date, end_date=end_date)
        if cached and cached.get("available"):
            return cached

    config = _load_config()
    username = config.get("username", "")
    password = config.get("password", "")
    if not username or not password:
        return empty

    try:
        from datetime import date

        cookies = _v2_login(username, password)
        if not cookies:
            return empty

        if start_date and end_date:
            start_str = start_date
            end_str = end_date
        else:
            end = date.today()
            start = end - timedelta(days=days)
            start_str = start.strftime("%Y%m%d")
            end_str = end.strftime("%Y%m%d")

        # Fetch heatmap
        heatmap_raw = _v2_get(
            f"/pomodoros/statistics/heatmap/{start_str}/{end_str}", cookies,
        )

        # Fetch distribution
        dist_raw = _v2_get(
            f"/pomodoros/statistics/dist/{start_str}/{end_str}", cookies,
        )

        # Parse heatmap
        daily = []
        total_minutes = 0
        if isinstance(heatmap_raw, list):
            for entry in heatmap_raw:
                dur = entry.get("duration", 0) if isinstance(entry, dict) else 0
                day = entry.get("day", "") if isinstance(entry, dict) else ""
                daily.append({"day": str(day), "duration": dur})
                total_minutes += dur

        # Parse distribution
        by_tag: dict = {}
        by_project: dict = {}
        by_task: dict = {}
        if isinstance(dist_raw, dict):
            by_tag = dist_raw.get("tagDurations", {})
            by_project = dist_raw.get("projectDurations", {})
            by_task = dist_raw.get("taskDurations", {})

        result = {
            "available": True,
            "total_minutes": total_minutes,
            "daily": daily,
            "by_tag": by_tag if isinstance(by_tag, dict) else {},
            "by_project": by_project if isinstance(by_project, dict) else {},
            "by_task": by_task if isinstance(by_task, dict) else {},
        }

        _save_focus_cache(days, result, start_date=start_date, end_date=end_date)
        return result

    except Exception as exc:
        import sys
        print(f"Warning: get_focus_data failed: {exc}", file=sys.stderr)
        return empty
