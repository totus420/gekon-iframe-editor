import json
import logging
import os
import queue
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any, Dict, Optional

from flask import Flask, jsonify, request, send_file, send_from_directory
from playwright.sync_api import Browser, sync_playwright

SLIDE_WIDTH = 1536
SLIDE_HEIGHT = 864
BASE_DIR = Path(__file__).resolve().parent
STATE_FILE = BASE_DIR / "state.json"
SCREENS_DIR = BASE_DIR / "screens"
BACKGROUND_DIR = BASE_DIR / "background"

logging.getLogger("werkzeug").setLevel(logging.ERROR)
logging.getLogger("flask").setLevel(logging.ERROR)

APP_HOST = os.environ.get("FRAME_EDITOR_HOST", "127.0.0.1")
APP_PORT = int(os.environ.get("FRAME_EDITOR_PORT", "5051"))
APP_BASE_URL = f"http://{APP_HOST}:{APP_PORT}"

def get_latest_background() -> Optional[Path]:
    if not BACKGROUND_DIR.exists():
        return None
    image_extensions = ('.png', '.jpg', '.jpeg', '.webp')
    background_files = [
        f for f in BACKGROUND_DIR.iterdir()
        if f.is_file() and f.suffix.lower() in image_extensions
    ]
    if not background_files:
        return None
    return max(background_files, key=lambda f: f.stat().st_mtime)

DEFAULT_STATE: Dict[str, Any] = {
    "currentPreset": None,
}

app = Flask(__name__)


def load_state() -> Dict[str, Any]:
    if not STATE_FILE.exists():
        return DEFAULT_STATE.copy()
    try:
        with STATE_FILE.open("r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return DEFAULT_STATE.copy()


def save_state(state: Dict[str, Any]) -> None:
    try:
        with STATE_FILE.open("w", encoding="utf-8") as f:
            json.dump(state, f, indent=2, ensure_ascii=False)
    except Exception:
        pass


class PlaywrightScreenshotService:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url
        self._jobs: "queue.Queue[Optional[dict]]" = queue.Queue()
        self._ready = threading.Event()
        self._worker = threading.Thread(target=self._run, daemon=True)
        self._worker.start()
        self._ready.wait(timeout=5)

    def capture(self, output_dir: Path, filename: str, texts: Optional[Dict[str, str]] = None, images: Optional[Dict[str, str]] = None) -> Path:
        result_event = threading.Event()
        job: dict = {
            "output_dir": output_dir,
            "filename": filename,
            "texts": texts,
            "images": images,
            "result": None,
            "error": None,
            "event": result_event,
        }
        self._jobs.put(job)
        result_event.wait()
        if job["error"]:
            raise job["error"]
        return job["result"]

    def _prepare_layout(self, page) -> None:
        page.evaluate(
            """() => {
                const body = document.body;
                body.style.margin = '0';
                body.style.backgroundColor = '#ffffff';
                body.style.display = 'block';
                window.scrollTo(0, 0);

                const mainCell = document.querySelector('.main-cell');
                if (mainCell) {
                    mainCell.style.display = 'none';
                }

                const grid = document.querySelector('.app-grid');
                if (grid) {
                    grid.style.display = 'block';
                    grid.style.height = 'auto';
                    grid.style.minHeight = '864px';
                    grid.style.maxHeight = 'none';
                }

                const slideCell = document.querySelector('.slide-cell');
                if (slideCell) {
                    slideCell.style.height = 'auto';
                    slideCell.style.minHeight = '864px';
                }

                const wrapper = document.querySelector('.body-wrapper');
                if (wrapper) {
                    wrapper.style.width = '1800px';
                    wrapper.style.height = '100vh';
                    wrapper.style.display = 'flex';
                    wrapper.style.alignItems = 'flex-start';
                    wrapper.style.justifyContent = 'center';
                    wrapper.style.padding = '0';
                    wrapper.style.margin = '0';
                    wrapper.style.backgroundColor = '#ffffff';
                }

                const viewport = document.querySelector('.slide-viewport');
                if (viewport) {
                    viewport.style.display = 'contents';
                }

                const stage = document.getElementById('slide-stage');
                if (stage) {
                    stage.style.margin = '0 auto';
                    stage.style.transform = 'scale(1)';
                    stage.style.marginTop = '0';
                }
            }"""
        )

    def _apply_texts(self, page, texts: Optional[Dict[str, str]]) -> None:
        if not texts:
            return
        page.evaluate(
            """(texts) => {
                const applyText = (id, value) => {
                    if (!value) return;
                    const el = document.getElementById(id);
                    if (el) el.textContent = value;
                };
                applyText('textHeader', texts.textHeader);
                applyText('textContent', texts.textContent);
                applyText('greenCaption', texts.greenCaption);
                applyText('orangeCaption', texts.orangeCaption);
            }""",
            texts
        )

    def _apply_images(self, page, images: Optional[Dict[str, str]]) -> None:
        if not images:
            return

        page.evaluate(
            """(images) => {
                const applyImage = (boxId, imagePath) => {
                    if (!imagePath) return;
                    const box = document.getElementById(boxId);
                    if (box) {
                        const imageUrl = `http://127.0.0.1:5557/api/thumbnail/event_categories/${encodeURIComponent(imagePath)}`;
                        box.style.backgroundImage = `url('${imageUrl}')`;
                        box.style.backgroundSize = 'cover';
                        box.style.backgroundPosition = 'center';
                        box.style.backgroundRepeat = 'no-repeat';
                    }
                };
                applyImage('orangeBox', images.orangeBox);
                applyImage('greenBox', images.greenBox);
            }""",
            images
        )

    def _run(self) -> None:
        playwright = None
        browser: Optional[Browser] = None
        try:
            playwright = sync_playwright().start()
            browser = playwright.chromium.launch(
                headless=True,
                args=[
                    "--no-sandbox",
                    "--disable-dev-shm-usage",
                    "--force-device-scale-factor=1",
                ],
            )
            self._ready.set()

            while True:
                job = self._jobs.get()
                if job is None:
                    break

                try:
                    output_dir: Path = job["output_dir"]
                    filename: str = job["filename"]
                    texts: Optional[Dict[str, str]] = job.get("texts")
                    images: Optional[Dict[str, str]] = job.get("images")

                    context = browser.new_context()
                    page = context.new_page()
                    page.set_viewport_size({"width": 1800, "height": 1100})

                    page.goto(self.base_url, wait_until="domcontentloaded", timeout=10000)
                    page.wait_for_selector("#slide-stage", timeout=10000)

                    self._prepare_layout(page)
                    self._apply_texts(page, texts)
                    self._apply_images(page, images)

                    try:
                        page.wait_for_function(
                            "() => document.fonts ? document.fonts.ready.then(() => true) : true",
                            timeout=5000,
                        )
                    except Exception:
                        pass

                    page.wait_for_timeout(500)

                    try:
                        page.wait_for_function(
                            "() => { const box = document.getElementById('greenBox'); return box && box.style.width && box.style.width !== '800px'; }",
                            timeout=3000,
                        )
                    except Exception:
                        pass

                    page.wait_for_timeout(100)

                    rect = page.evaluate(
                        """() => {
                            const rect = document.getElementById('slide-stage').getBoundingClientRect();
                            return {
                                x: rect.x,
                                y: rect.y,
                                width: rect.width,
                                height: rect.height
                            };
                        }"""
                    )

                    left = max(0, round(rect.get("x", 0)))
                    top = max(0, round(rect.get("y", 0)))
                    width = SLIDE_WIDTH
                    height = SLIDE_HEIGHT

                    output_dir.mkdir(parents=True, exist_ok=True)
                    timestamp = int(time.time())
                    base_name = filename.replace('.png', '').replace('.jpg', '')
                    output_path = output_dir / f"{base_name}_{timestamp}.jpg"

                    page.screenshot(
                        path=str(output_path),
                        type="jpeg",
                        quality=92,
                        full_page=True,
                        clip={"x": left, "y": top, "width": width, "height": height},
                    )

                    context.close()
                    job["result"] = output_path
                    job["event"].set()

                except Exception as e:
                    job["error"] = e
                    job["event"].set()

        except Exception as e:
            self._ready.set()
        finally:
            if browser:
                browser.close()
            if playwright:
                playwright.stop()


screenshot_service = None


@app.route("/")
def index():
    return send_file(BASE_DIR / "static_frame" / "index.html")


@app.route("/favicon.ico")
def favicon():
    return "", 204


@app.route("/static/<filename>")
def static_files(filename):
    static_path = BASE_DIR / "static_frame"
    return send_from_directory(static_path, filename)


@app.route("/background-image")
def background_image():
    background_file = get_latest_background()
    if background_file and background_file.exists():
        return send_file(background_file)
    return "", 404


@app.route("/api/state", methods=["GET", "POST"])
def api_state():
    if request.method == "POST":
        try:
            state = request.get_json()
            save_state(state)
            return jsonify({"success": True})
        except Exception as e:
            return jsonify({"success": False, "error": str(e)}), 400

    state = load_state()
    return jsonify({
        "state": state,
        "dimensions": {"width": SLIDE_WIDTH, "height": SLIDE_HEIGHT},
    })


@app.route("/api/screenshot", methods=["POST"])
def api_screenshot():
    try:
        data = request.get_json() or {}
        texts = data.get("texts")
        images = data.get("images")

        timestamp = int(time.time() * 1000)
        filename = f"screen_{timestamp}"
        output_path = screenshot_service.capture(SCREENS_DIR, filename, texts, images)

        return jsonify({
            "success": True,
            "path": f"/screens/{output_path.name}",
            "message": "Screenshot saved"
        })
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/screens/<path:filename>")
def serve_screen(filename):
    return send_from_directory(SCREENS_DIR, filename)


@app.route("/api/available-presets")
def available_presets():
    presets_dir = BASE_DIR / "slides_templates" / "presets"
    presets = []
    if presets_dir.exists():
        for entry in presets_dir.iterdir():
            if entry.name.startswith('preset-') and entry.suffix == '.json':
                try:
                    presets.append(int(entry.stem.replace('preset-', '')))
                except ValueError:
                    continue
    return jsonify({'presets': sorted(presets)})


@app.route("/api/presets/<path:filename>")
def serve_presets(filename: str):
    return send_from_directory(BASE_DIR / "slides_templates" / "presets", filename)


def run_server():
    global screenshot_service

    SCREENS_DIR.mkdir(exist_ok=True)
    BACKGROUND_DIR.mkdir(exist_ok=True)
    embedded = os.environ.get("FRAME_EDITOR_EMBEDDED") == "1"

    def run_flask():
        app.run(host=APP_HOST, port=APP_PORT, debug=False, use_reloader=False, threaded=True)

    flask_thread = threading.Thread(target=run_flask, daemon=True)
    flask_thread.start()

    time.sleep(2)

    screenshot_service = PlaywrightScreenshotService(APP_BASE_URL)

    if not embedded:
        webbrowser.open(APP_BASE_URL)

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    run_server()
