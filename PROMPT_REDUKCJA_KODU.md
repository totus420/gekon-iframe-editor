Cel: uprościć kod, zachowując kluczowe funkcje (per‑page tła z visual_overrides, snapshoty tekst/obrazy/preset, podgląd iframe PDF/slideshow, eksport do Google Slides/PPTX).

Repo (iframe editor):
- Backend Flask: parsuje pagesData z eksportu HTML, nakłada visual_overrides, serwuje iframe i proxy /background*/.
- Iframe UI: edycja slajdów z presetami, zapisywanie snapshotów do export_saved_pages.json, podgląd na 5557.
- Eksport: payload do slides_generator z per‑page tłem/obrazami.

Co musi zostać:
1) Per‑page background: pagesData ma pole background z visual_overrides; eksport wysyła /background/{filename}; serwer 5557/5051 serwuje i proxy.
2) Snapshoty: zapis tekstów/obrazów/presetów (export_saved_pages.json), podgląd korzysta z merge z parsed pagesData i placeholder fallback.
3) Eksport do Slides/PPTX: payload z parsed_header/parsed_content + obrazy + preset_id, tła per‑page.
4) Podgląd iframe: slideshow/pdf, przełączanie stron, render snapshotów lub domyślny canvas.
5) Statyczne assety iframe (style/app.js/preset json/galerie) muszą działać.

Co można usuwać:
- UI przyciski screenshot/toggle font color (backend Playwright zostawić).
- Martwy/zdublowany kod w JS/py/templates; nadmiarowe logi/komentarze.

Pliki do przeglądu:
- export_handler_with_iframe_new.py (parse/merge visual overrides, proxy)
- templates/export_iframe.html (UI + logika podglądu)
- (jeśli występują) statyczne pliki iframe: app.js/styles/preset json

Wynik:
- Minimalny, czytelny kod bez martwych funkcji/UI, przy zachowaniu funkcji 1‑5.
- Krótki changelog co usunięto/uprościlono.
