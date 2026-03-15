"""TickTick API integration for reading list and focus tracking.

Uses TickTick's Open API (OAuth2) to retrieve tasks tagged 'Reading'
and focus session data.

Setup: Run `ai-secretary ticktick setup` to configure OAuth credentials.
"""
from __future__ import annotations

import json
import webbrowser
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlencode, urlparse, parse_qs

import urllib.request
import urllib.error

TICKTICK_CONFIG_PATH = Path.home() / ".ai-secretary" / "ticktick.json"

BASE_URL = "https://api.ticktick.com/open/v1"
AUTH_URL = "https://ticktick.com/oauth/authorize"
TOKEN_URL = "https://ticktick.com/oauth/token"
REDIRECT_URI = "http://localhost:18321/callback"
SCOPES = "tasks:read"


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


def get_all_projects() -> list[dict]:
    """Get all TickTick projects."""
    result = _api_get("/project")
    return result if isinstance(result, list) else []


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
