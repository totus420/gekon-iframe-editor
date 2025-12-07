from flask import Flask, render_template, request, jsonify, send_from_directory
import os
import json
import requests
import subprocess
import sys
import time
import atexit
import logging
import webbrowser
import threading
import re
from bs4 import BeautifulSoup

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATES_DIR = os.path.join(SCRIPT_DIR, 'templates')
FRAME_SERVER_PATH = os.path.join(SCRIPT_DIR, 'ref1', 'server.py')
SAVED_PAGES_FILE = os.path.join(SCRIPT_DIR, 'export_saved_pages.json')

_parent_dir = os.path.dirname(SCRIPT_DIR)
_storage_export = os.path.join(_parent_dir, 'storage', 'banda_beta', 'export')
_storage_img = os.path.join(_parent_dir, 'storage', 'banda_beta', 'img')

if os.path.exists(_storage_export):
    EXPORT_DIR = _storage_export
else:
    EXPORT_DIR = os.path.join(SCRIPT_DIR, 'export')

if os.path.exists(_storage_img):
    IMG_DIR = _storage_img
else:
    IMG_DIR = os.path.join(SCRIPT_DIR, 'img')

app = Flask(__name__, static_folder=None, template_folder=TEMPLATES_DIR)
app.config['SECRET_KEY'] = 'export-iframe-secret-key'

PORT = 5557
frame_server_process = None
_image_lookup_cache = {}


def resolve_image_path(requested_path, img_dir):
    """Find image path in the local storage, supporting legacy category names"""
    if not requested_path:
        return None

    cache_key = (img_dir, requested_path)
    if cache_key in _image_lookup_cache:
        return _image_lookup_cache[cache_key]

    direct_path = os.path.join(img_dir, requested_path)
    if os.path.exists(direct_path):
        _image_lookup_cache[cache_key] = direct_path
        return direct_path

    base_name = os.path.basename(requested_path)
    sanitized = re.sub(r'__[^.]+(?=\.)', '', base_name)

    found_path = None
    for root, _, files in os.walk(img_dir):
        if sanitized in files:
            found_path = os.path.join(root, sanitized)
            break

    _image_lookup_cache[cache_key] = found_path
    return found_path

def log_server(msg, level='info'):
    """Terminal logging for server operations"""
    timestamp = time.strftime('%H:%M:%S')
    if level == 'error':
        print(f"[{timestamp}] [EXPORT_IFRAME] {msg}")

def load_saved_pages():
    if not os.path.exists(SAVED_PAGES_FILE):
        log_server(f"No saved pages file found, creating new one")
        return {}
    try:
        with open(SAVED_PAGES_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
            log_server(f"Loaded {len(data)} saved pages from {SAVED_PAGES_FILE}")
            return data
    except Exception as e:
        log_server(f"Error loading saved pages: {e}", level='error')
        return {}

def save_saved_pages(pages_data):
    try:
        with open(SAVED_PAGES_FILE, 'w', encoding='utf-8') as f:
            json.dump(pages_data, f, indent=2, ensure_ascii=False)
        log_server(f"Saved {len(pages_data)} pages to {SAVED_PAGES_FILE}")
        return True
    except Exception as e:
        log_server(f"Error saving pages: {e}", level='error')
        return False

saved_pages_data = load_saved_pages()

def get_newest_html_from_export():
    """Find the newest HTML file in export directory"""
    try:
        if not os.path.exists(EXPORT_DIR):
            log_server(f"Export directory not found: {EXPORT_DIR}", level='error')
            return None

        html_files = [f for f in os.listdir(EXPORT_DIR) if f.endswith('.html')]
        if not html_files:
            log_server("No HTML files found in export directory", level='error')
            return None

        html_files.sort(key=lambda f: os.path.getmtime(os.path.join(EXPORT_DIR, f)), reverse=True)
        newest = html_files[0]
        return os.path.join(EXPORT_DIR, newest)
    except Exception as e:
        log_server(f"Error finding newest HTML: {e}", level='error')
        return None

def extract_header_from_text(text_content):
    """Extract header (uppercase until first lowercase or '+') and the rest"""
    if not text_content:
        return "", ""

    text = text_content.strip()

    # 1) If '+' present, treat it as hard delimiter between header and content
    plus_idx = text.find('+')
    if plus_idx != -1:
        header = text[:plus_idx].strip()
        content = text[plus_idx + 1 :].strip()
        if header:
            return header, content

    # 2) Otherwise, split at first lowercase (if any)
    lower_match = re.search(r'[a-zęółśążźćń]', text)
    if lower_match:
        idx = lower_match.start()
        header = text[:idx].strip()
        content = text[idx:].strip()
        if header:
            return header, content

    # 3) Fallback: treat entire text as header if uppercase-ish
    if text and text.upper() == text:
        return text, ""

    return "", text

def parse_pages_data_from_html(html_path):
    """Parse pagesData array from exported HTML file"""
    try:
        with open(html_path, 'r', encoding='utf-8') as f:
            html_content = f.read()

        soup = BeautifulSoup(html_content, 'html.parser')
        scripts = soup.find_all('script')

        for script in scripts:
            script_text = script.string
            if script_text and 'const pagesData' in script_text:
                match = re.search(r'const pagesData\s*=\s*(\[.*?\]);', script_text, re.DOTALL)
                if match:
                    pages_json = match.group(1)
                    pages_data = json.loads(pages_json)
                    for page in pages_data:
                        header, content = extract_header_from_text(page.get('text_content', ''))
                        page['parsed_header'] = header
                        page['parsed_content'] = content

                    return pages_data

        return []
    except Exception as e:
        log_server(f"Error parsing HTML: {e}", level='error')
        return []

@app.route('/favicon.ico')
def favicon():
    return '', 204

@app.route('/')
def index():
    newest_html = get_newest_html_from_export()
    if not newest_html:
        return "<h1>Error</h1><p>No HTML files found in export directory</p>", 404

    pages_data = parse_pages_data_from_html(newest_html)
    if not pages_data:
        return "<h1>Error</h1><p>Could not parse pages from HTML</p>", 404

    return render_template('export_iframe.html',
                          page_count=len(pages_data),
                          pages_data=json.dumps(pages_data, ensure_ascii=False))

@app.route('/frame/api/<path:api_path>', methods=['GET', 'POST', 'PUT', 'DELETE', 'PATCH'])
def frame_api_wrapper(api_path):
    """Forward /frame/api/* to ref1 server /api/*"""
    try:
        request_body = None if request.method in ['GET', 'HEAD', 'DELETE'] else request.get_data()
        proxy_headers = {k: v for k, v in request.headers if k.lower() not in ['host', 'content-length', 'if-modified-since', 'if-none-match', 'cache-control']}
        filtered_params = {k: v for k, v in request.args.items() if k != 'panel'}

        response = requests.request(
            method=request.method,
            url=f'http://127.0.0.1:5051/api/{api_path}',
            data=request_body,
            params=filtered_params,
            headers=proxy_headers,
            timeout=30,
            allow_redirects=False
        )

        headers = {k: v for k, v in response.headers.items()
                  if k.lower() not in ['content-encoding', 'content-length', 'transfer-encoding']}
        return response.content, response.status_code, headers
    except Exception as e:
        log_server(f"API ERROR: {str(e)}", level='error')
        return f'Error: {str(e)}', 503

@app.route('/frame/screens/<path:filename>')
def frame_screens_proxy(filename):
    """Forward /frame/screens/* to ref1 server /screens/*"""
    try:
        request_body = None if request.method in ['GET', 'HEAD', 'DELETE'] else request.get_data()
        proxy_headers = {k: v for k, v in request.headers if k.lower() not in ['host', 'content-length', 'if-modified-since', 'if-none-match', 'cache-control']}

        response = requests.request(
            method=request.method,
            url=f'http://127.0.0.1:5051/screens/{filename}',
            data=request_body,
            params=request.args,
            headers=proxy_headers,
            timeout=30,
            allow_redirects=False
        )
        headers = {k: v for k, v in response.headers.items()
                  if k.lower() not in ['content-encoding', 'content-length', 'transfer-encoding']}
        return response.content, response.status_code, headers
    except Exception as e:
        return f'Error: {str(e)}', 503

@app.route('/background-image')
def frame_background_image():
    """Forward /background-image to ref1 server"""
    try:
        proxy_headers = {k: v for k, v in request.headers if k.lower() not in ['host', 'content-length', 'if-modified-since', 'if-none-match', 'cache-control']}
        response = requests.get(
            'http://127.0.0.1:5051/background-image',
            headers=proxy_headers,
            timeout=15,
            allow_redirects=False
        )
        headers = {k: v for k, v in response.headers.items()
                   if k.lower() not in ['content-encoding', 'content-length', 'transfer-encoding']}
        return response.content, response.status_code, headers
    except Exception as e:
        log_server(f"BACKGROUND PROXY ERROR: {e}", level='error')
        return f'Error: {e}', 503

@app.route('/static/<path:filename>')
def frame_static_proxy(filename):
    """Forward /static/* to ref1 server static files"""
    try:
        proxy_headers = {k: v for k, v in request.headers if k.lower() not in ['host', 'content-length', 'if-modified-since', 'if-none-match', 'cache-control']}
        target_url = f'http://127.0.0.1:5051/static/{filename}'

        response = requests.get(
            target_url,
            headers=proxy_headers,
            timeout=15,
            allow_redirects=False
        )
        headers = {k: v for k, v in response.headers.items()
                   if k.lower() not in ['content-encoding', 'content-length', 'transfer-encoding']}
        return response.content, response.status_code, headers
    except Exception as e:
        log_server(f"STATIC PROXY ERROR: {e}", level='error')
        return f'Error: {e}', 503

@app.route('/api/save-snapshot/<int:page>', methods=['POST'])
def save_snapshot(page):
    global saved_pages_data
    try:
        data = request.get_json()
        page_key = str(page)


        saved_pages_data[page_key] = {
            'presetId': data.get('presetId'),
            'texts': data.get('texts'),
            'snapshotHtml': data.get('snapshotHtml'),
            'hasSnapshot': data.get('hasSnapshot', True)
        }

        if save_saved_pages(saved_pages_data):
            return jsonify({'ok': True})
        return jsonify({'ok': False, 'error': 'Save failed'}), 500
    except Exception as e:
        log_server(f"Error saving snapshot: {e}", level='error')
        return jsonify({'ok': False, 'error': str(e)}), 500

@app.route('/api/saved-pages', methods=['GET'])
def get_saved_pages():
    newest_html = get_newest_html_from_export()
    if not newest_html:
        return jsonify({})

    pages_data = parse_pages_data_from_html(newest_html)
    page_count = len(pages_data)

    filtered_pages = {}
    for key, value in saved_pages_data.items():
        try:
            if int(key) <= page_count:
                filtered_pages[key] = value
        except:
            continue

    return jsonify(filtered_pages)

@app.route('/api/pages-data', methods=['GET'])
def get_pages_data():
    """Return parsed pages data for frontend"""
    newest_html = get_newest_html_from_export()
    if not newest_html:
        return jsonify({'error': 'No HTML found'}), 404

    pages_data = parse_pages_data_from_html(newest_html)
    return jsonify(pages_data)

@app.route('/frame-snapshot/<int:page>')
def serve_snapshot(page):
    page_key = str(page)
    if page_key in saved_pages_data and 'snapshotHtml' in saved_pages_data[page_key]:
        return saved_pages_data[page_key]['snapshotHtml'], 200, {'Content-Type': 'text/html; charset=utf-8'}
    return '', 404

@app.route('/frame/', defaults={'path': ''})
@app.route('/frame/<path:path>')
def frame_proxy(path):
    """Proxy route for ref1 frame editor - forward to http://127.0.0.1:5051/"""
    frame_url = 'http://127.0.0.1:5051/'

    url = frame_url + path
    if request.query_string:
        url += '?' + request.query_string.decode('utf-8')


    try:
        request_body = None if request.method in ['GET', 'HEAD', 'DELETE'] else request.get_data()
        proxy_headers = {k: v for k, v in request.headers if k.lower() not in ['host', 'if-modified-since', 'if-none-match', 'cache-control']}

        response = requests.request(
            method=request.method,
            url=url,
            data=request_body,
            headers=proxy_headers,
            timeout=30,
            allow_redirects=False
        )

        content_type = response.headers.get('content-type', '')

        panel = request.args.get('panel')
        response_content = response.content

        if content_type.startswith('text/html') and response.status_code == 200 and panel in ['left', 'right']:
            try:
                html_text = response.content.decode('utf-8')

                if panel == 'left':
                    inject_css = '''<style>
                        .slide-cell { display: none !important; }
                        .app-grid { grid-template-columns: 1fr !important; grid-template-areas: "main" !important; }
                        body { overflow: hidden !important; }
                        .main-cell { overflow: hidden !important; }
                    </style>'''
                else:
                    inject_css = '''<style>
                        .main-cell { display: none !important; }
                        .app-grid { grid-template-columns: 1fr !important; grid-template-areas: "slide" !important; }
                    </style>'''

                html_text = html_text.replace('</head>', f'{inject_css}</head>')
                response_content = html_text.encode('utf-8')
            except:
                pass

        headers = {k: v for k, v in response.headers.items()
                  if k.lower() not in ['content-encoding', 'content-length']}

        headers['X-Frame-Options'] = 'ALLOWALL'
        headers['Access-Control-Allow-Origin'] = '*'

        return response_content, response.status_code, headers
    except Exception as e:
        log_server(f"PROXY ERROR: {str(e)}", level='error')
        return f'Error connecting to frame server: {str(e)}', 503

@app.route('/manager/api/thumbnail/<path:filepath>')
@app.route('/api/thumbnail/<path:filepath>')
def serve_thumbnail(filepath):
    """Serve thumbnails from img directory"""
    if not os.path.exists(IMG_DIR):
        return jsonify({"error": "Image directory not found"}), 404

    resolved = resolve_image_path(filepath, IMG_DIR)
    if not resolved or not os.path.exists(resolved):
        return jsonify({"error": "Image not found"}), 404

    resolved_dir = os.path.dirname(resolved)
    resolved_name = os.path.basename(resolved)
    return send_from_directory(resolved_dir, resolved_name)

@app.route('/img/<path:filepath>')
@app.route('/manager/img/<path:filepath>')
def serve_img(filepath):
    if not os.path.exists(IMG_DIR):
        return jsonify({"error": "Image directory not found"}), 404

    resolved = resolve_image_path(filepath, IMG_DIR)
    if not resolved or not os.path.exists(resolved):
        return jsonify({"error": "Image not found"}), 404

    resolved_dir = os.path.dirname(resolved)
    resolved_name = os.path.basename(resolved)
    return send_from_directory(resolved_dir, resolved_name)

def cleanup_frame_server_process():
    global frame_server_process
    if frame_server_process:
        log_server("Cleaning up frame server process", level='error')
        try:
            frame_server_process.terminate()
            frame_server_process.wait(timeout=5)
        except:
            try:
                frame_server_process.kill()
            except:
                pass
        frame_server_process = None

def start_frame_server():
    global frame_server_process

    frame_path = str(FRAME_SERVER_PATH)
    if not os.path.exists(frame_path):
        log_server(f"Frame server not found: {frame_path}", level='error')
        return False

    try:
        log_server(f"Starting frame server: {frame_path}", level='error')
        env = os.environ.copy()
        env['FRAME_EDITOR_EMBEDDED'] = '1'
        frame_server_process = subprocess.Popen(
            [sys.executable, frame_path],
            cwd=os.path.dirname(frame_path),
            stdout=None,
            stderr=None,
            env=env,
            start_new_session=True
        )
        time.sleep(1.5)
        if frame_server_process.poll() is None:
            return True
        else:
            log_server("Frame server failed to start", level='error')
            return False
    except Exception as e:
        log_server(f"Error starting frame server: {e}", level='error')
        return False

def open_browser():
    time.sleep(1.5)
    url = f'http://127.0.0.1:{PORT}'
    webbrowser.open(url)

if __name__ == '__main__':
    # Silent startup unless errors occur

    start_frame_server()
    atexit.register(cleanup_frame_server_process)

    log = logging.getLogger('werkzeug')
    log.setLevel(logging.ERROR)

    threading.Timer(1.5, open_browser).start()
    try:
        app.run(host='0.0.0.0', port=PORT, debug=False)
    finally:
        cleanup_frame_server_process()
