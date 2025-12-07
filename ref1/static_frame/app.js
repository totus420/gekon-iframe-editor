const SLIDE_WIDTH = 1536;
const SLIDE_HEIGHT = 864;

const stageEl = document.getElementById("slide-stage");
const presetControls = document.getElementById("preset-controls");
const captureScreenButton = document.getElementById("capture-screen");

const greenBox = document.getElementById("greenBox");
const orangeBox = document.getElementById("orangeBox");
const greenCaption = document.getElementById("greenCaption");
const orangeCaption = document.getElementById("orangeCaption");
const textHeader = document.getElementById("textHeader");
const textContent = document.getElementById("textContent");

const BASE_PATH = window.location.pathname.startsWith("/frame") ? "/frame" : "";
const apiPath = (path) => `${BASE_PATH}${path.startsWith("/") ? path : `/${path}`}`;

const urlParams = new URLSearchParams(window.location.search);
const panelMode = urlParams.get('panel');

let currentPreset = null;
let availablePresets = [];
let savedPreset = null;
let savedTexts = null;
let currentLoadPresetId = 0;

textHeader.dataset.lastBackgroundColor = '#ffeb3b';
textContent.dataset.lastBackgroundColor = '#81c784';

init();

async function init() {
    try {
        const statePayload = await fetchState();
        savedPreset = statePayload.state?.currentPreset || null;

        bindEvents();
        loadAvailablePresets();
    } catch (error) {
    }
}

function bindEvents() {
    if (captureScreenButton) {
        captureScreenButton.addEventListener("click", captureScreen);
    }
}

async function fetchState() {
    const response = await fetch(apiPath("/api/state"));
    return await response.json();
}

async function flushState(preset = null) {
    const response = await fetch(apiPath("/api/state"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ currentPreset: preset })
    });
    return await response.json();
}

async function captureScreen() {
    if (!captureScreenButton) return;

    captureScreenButton.disabled = true;

    try {
        let texts = null;
        let images = null;

        if (panelMode === 'left') {
            try {
                const rightIframe = window.parent.document.getElementById('slide-iframe-right');
                if (rightIframe && rightIframe.contentDocument) {
                    const iframeDoc = rightIframe.contentDocument;
                    const textHeaderEl = iframeDoc.getElementById('textHeader');
                    const textContentEl = iframeDoc.getElementById('textContent');
                    const greenCaptionEl = iframeDoc.getElementById('greenCaption');
                    const orangeCaptionEl = iframeDoc.getElementById('orangeCaption');
                    const orangeBoxEl = iframeDoc.getElementById('orangeBox');
                    const greenBoxEl = iframeDoc.getElementById('greenBox');

                    texts = {
                        textHeader: textHeaderEl ? textHeaderEl.textContent : null,
                        textContent: textContentEl ? textContentEl.textContent : null,
                        greenCaption: greenCaptionEl ? greenCaptionEl.textContent : null,
                        orangeCaption: orangeCaptionEl ? orangeCaptionEl.textContent : null
                    };

                    images = {};
                    if (orangeBoxEl && orangeBoxEl.dataset.imagePath) {
                        images.orangeBox = orangeBoxEl.dataset.imagePath;
                    }
                    if (greenBoxEl && greenBoxEl.dataset.imagePath) {
                        images.greenBox = greenBoxEl.dataset.imagePath;
                    }
                }
            } catch (e) {
            }
        } else {
            texts = {
                textHeader: textHeader ? textHeader.textContent : null,
                textContent: textContent ? textContent.textContent : null,
                greenCaption: greenCaption ? greenCaption.textContent : null,
                orangeCaption: orangeCaption ? orangeCaption.textContent : null
            };

            images = {};
            if (orangeBox && orangeBox.dataset.imagePath) {
                images.orangeBox = orangeBox.dataset.imagePath;
            }
            if (greenBox && greenBox.dataset.imagePath) {
                images.greenBox = greenBox.dataset.imagePath;
            }
        }

        const response = await fetch(apiPath("/api/screenshot"), {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ texts, images })
        });

        const payload = await response.json();

        if (!response.ok || !payload.success) {
            throw new Error(payload.error || "Screenshot failed");
        }
    } catch (error) {
    } finally {
        captureScreenButton.disabled = false;
    }
}

function positionCaption(captionElement, boxElement, offset = 12) {
    if (!captionElement || !boxElement) return;
    const width = parseInt(boxElement.style.width, 10) || boxElement.offsetWidth || 0;
    const height = parseInt(boxElement.style.height, 10) || boxElement.offsetHeight || 0;
    const left = parseInt(boxElement.style.left, 10) || 0;
    const top = parseInt(boxElement.style.top, 10) || 0;

    captionElement.style.left = `${left + width / 2}px`;
    captionElement.style.top = `${top + height + offset}px`;
    captionElement.style.transform = 'translate(-50%, 0)';
}

function autoResizeText(element) {
    if (!element) return;
    element.style.height = 'auto';
    element.style.height = `${element.scrollHeight}px`;
}

function setupTextFieldEvents(element) {
    if (!element) return;
    element.addEventListener('input', () => autoResizeText(element));
    element.addEventListener('blur', () => autoResizeText(element));
}

function applyContentBackgroundColor(bgColor, textColor) {
    const effectiveBg = bgColor || textContent.dataset.lastBackgroundColor || '#81c784';
    const effectiveText = textColor || textContent.style.color || '#000000';
    textContent.style.backgroundColor = effectiveBg;
    textContent.style.color = effectiveText;
    textContent.dataset.lastBackgroundColor = effectiveBg;
    greenCaption.style.backgroundColor = effectiveBg;
    orangeCaption.style.backgroundColor = effectiveBg;
}

function setActivePreset(presetNumber) {
    currentPreset = presetNumber;
    document.querySelectorAll('.pill-button[data-preset]').forEach(btn => {
        btn.classList.toggle('active', Number(btn.dataset.preset) === presetNumber);
    });
}

function updatePresetButtons() {
    presetControls.innerHTML = '';
    if (!availablePresets.length) {
        const hint = document.createElement('p');
        hint.className = 'preset-empty';
        hint.textContent = 'Brak presetów.';
        presetControls.appendChild(hint);
        return;
    }

    availablePresets.forEach(number => {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'pill-button primary';
        btn.dataset.preset = number;
        btn.textContent = number;
        btn.addEventListener('click', () => loadPreset(number));
        if (number === currentPreset) {
            btn.classList.add('active');
        }
        presetControls.appendChild(btn);
    });
}

function loadPreset(presetNumber, skipMessage = false, source = 'MANUAL') {
    const loadId = ++currentLoadPresetId;

    fetch(apiPath(`/api/presets/preset-${presetNumber}.json`))
        .then(response => response.json())
        .then(preset => {
            if (loadId !== currentLoadPresetId) {
                return;
            }

            applyPreset(preset);
            setActivePreset(presetNumber);

            flushState(presetNumber);
            if (!skipMessage && panelMode === 'left' && window.parent !== window) {
                window.parent.postMessage({type: 'presetChanged', preset: presetNumber}, '*');
            }
        })
        .catch(err => {
            alert(`Nie udało się wczytać preset-${presetNumber}.json`);
        });
}

function applyPreset(preset) {
    if (!preset) return;
    const { green, orange, header, content, slide } = preset;

    if (green) {
        if (Number.isFinite(green.w)) greenBox.style.width = `${green.w}px`;
        if (Number.isFinite(green.h)) greenBox.style.height = `${green.h}px`;
        if (Number.isFinite(green.x)) greenBox.style.left = `${green.x}px`;
        if (Number.isFinite(green.y)) greenBox.style.top = `${green.y}px`;

        if (green.circle) {
            greenBox.style.borderRadius = '50%';
        } else if (green.rounded) {
            const w = parseInt(greenBox.style.width, 10) || 100;
            const h = parseInt(greenBox.style.height, 10) || 100;
            const radius = Math.round(Math.min(w, h) * 0.05);
            greenBox.style.borderRadius = `${radius}px`;
        } else {
            greenBox.style.borderRadius = '0px';
        }

        greenBox.style.display = green.hidden ? 'none' : 'block';

        if (green.captionEnabled && typeof green.captionText === 'string') {
            greenCaption.textContent = green.captionText;
            greenCaption.style.display = 'block';
            if (Number.isFinite(green.captionSize)) {
                greenCaption.style.fontSize = `${green.captionSize}px`;
            }
            positionCaption(greenCaption, greenBox);
        } else {
            greenCaption.style.display = 'none';
        }

        const contentBg = textContent.dataset.lastBackgroundColor || '#81c784';
        greenCaption.style.backgroundColor = green.captionBackgroundColor || contentBg;
        greenCaption.style.color = green.captionColor || '#000000';
    }

    if (orange) {
        if (Number.isFinite(orange.w)) orangeBox.style.width = `${orange.w}px`;
        if (Number.isFinite(orange.h)) orangeBox.style.height = `${orange.h}px`;
        if (Number.isFinite(orange.x)) orangeBox.style.left = `${orange.x}px`;
        if (Number.isFinite(orange.y)) orangeBox.style.top = `${orange.y}px`;

        if (orange.circle) {
            orangeBox.style.borderRadius = '50%';
        } else if (orange.rounded) {
            const w = parseInt(orangeBox.style.width, 10) || 100;
            const h = parseInt(orangeBox.style.height, 10) || 100;
            const radius = Math.round(Math.min(w, h) * 0.05);
            orangeBox.style.borderRadius = `${radius}px`;
        } else {
            orangeBox.style.borderRadius = '0px';
        }

        orangeBox.style.display = orange.hidden ? 'none' : 'block';

        if (orange.captionEnabled && typeof orange.captionText === 'string') {
            orangeCaption.textContent = orange.captionText;
            orangeCaption.style.display = 'block';
            if (Number.isFinite(orange.captionSize)) {
                orangeCaption.style.fontSize = `${orange.captionSize}px`;
            }
            positionCaption(orangeCaption, orangeBox);
        } else {
            orangeCaption.style.display = 'none';
        }

        const contentBg = textContent.dataset.lastBackgroundColor || '#81c784';
        orangeCaption.style.backgroundColor = orange.captionBackgroundColor || contentBg;
        orangeCaption.style.color = orange.captionColor || '#000000';
    }

    if (header) {
        if (Number.isFinite(header.x)) textHeader.style.left = `${header.x}px`;
        if (Number.isFinite(header.y)) textHeader.style.top = `${header.y}px`;
        if (Number.isFinite(header.fontSize)) textHeader.style.fontSize = `${header.fontSize}px`;
        if (Number.isFinite(header.marginLeft)) textHeader.style.paddingLeft = `${header.marginLeft}px`;
        if (Number.isFinite(header.marginRight)) textHeader.style.paddingRight = `${header.marginRight}px`;
        if (typeof header.text === 'string') {
            textHeader.textContent = header.text;
        }
        if (header.fontFamily) textHeader.style.fontFamily = header.fontFamily;
        textHeader.style.fontWeight = header.bold ? 'bold' : 'normal';
        textHeader.style.fontStyle = header.italic ? 'italic' : 'normal';
        textHeader.style.textDecoration = header.underline ? 'underline' : 'none';
        textHeader.style.backgroundColor = header.backgroundColor !== undefined ? header.backgroundColor : '#ffeb3b';
        textHeader.style.color = header.color || '#000000';
        textHeader.dataset.lastBackgroundColor = textHeader.style.backgroundColor;

        textHeader.style.display = header.hidden ? 'none' : 'inline-block';
    }

    if (content) {
        if (Number.isFinite(content.x)) textContent.style.left = `${content.x}px`;
        if (Number.isFinite(content.y)) textContent.style.top = `${content.y}px`;
        if (Number.isFinite(content.fontSize)) textContent.style.fontSize = `${content.fontSize}px`;
        if (Number.isFinite(content.marginLeft)) textContent.style.paddingLeft = `${content.marginLeft}px`;
        if (Number.isFinite(content.marginRight)) textContent.style.paddingRight = `${content.marginRight}px`;
        if (typeof content.text === 'string') {
            textContent.textContent = content.text;
        }
        if (content.fontFamily) textContent.style.fontFamily = content.fontFamily;
        textContent.style.fontWeight = content.bold ? 'bold' : 'normal';
        textContent.style.fontStyle = content.italic ? 'italic' : 'normal';
        textContent.style.textDecoration = content.underline ? 'underline' : 'none';
        const bgColor = content.backgroundColor !== undefined ? content.backgroundColor : '#81c784';
        const textColor = content.color || '#000000';
        applyContentBackgroundColor(bgColor, textColor);

        textContent.style.display = content.hidden ? 'none' : 'inline-block';
    }

    if (slide && slide.backgroundColor) {
        stageEl.style.backgroundColor = slide.backgroundColor;
    }

    const forceResize = (el, label, desiredFontSize = null) => {
        if (!el) return;
        const prevVisibility = el.style.visibility;
        el.style.visibility = 'hidden';

        const computeAndSet = (tag) => {
            const cs = getComputedStyle(el);
            const padTop = parseFloat(cs.paddingTop) || 0;
            const padBottom = parseFloat(cs.paddingBottom) || 0;
            const fontSize = desiredFontSize || parseFloat(cs.fontSize) || 32;
            const lineHeightPx = Math.max(fontSize * 1.1, parseFloat(cs.lineHeight) || fontSize * 1.2);

            el.style.lineHeight = `${lineHeightPx}px`;

            el.style.height = 'auto';
            const natural = el.scrollHeight;
            const minHeight = Math.max(natural, lineHeightPx + padTop + padBottom);
            el.style.height = `${Math.ceil(minHeight)}px`;
        };

        // Measure once synchronously
        computeAndSet('sync');

        // Reveal as soon as next frame to avoid visible jump
        requestAnimationFrame(() => {
            computeAndSet('raf');
            el.style.visibility = prevVisibility || 'visible';
        });

        // Safety recompute after fonts (if any)
        if (document.fonts && document.fonts.ready) {
            document.fonts.ready.then(() => {
                computeAndSet('fonts');
                el.style.visibility = prevVisibility || 'visible';
            }).catch(() => {});
        }

        // Final safety recompute a bit later
        setTimeout(() => {
            computeAndSet('t200');
            el.style.visibility = prevVisibility || 'visible';
        }, 200);
    };

    forceResize(textHeader, 'header', header?.fontSize || null);
    forceResize(textContent, 'content', content?.fontSize || null);

    if (savedTexts && panelMode === 'right') {
        applyTexts(savedTexts);
    }
}

function loadAvailablePresets() {
    fetch(apiPath("/api/available-presets"))
        .then(response => response.json())
        .then(data => {
            availablePresets = (data.presets || []).sort((a, b) => a - b);
            updatePresetButtons();

            if (availablePresets.length > 0 && panelMode !== 'right' && window.parent === window) {
                const presetToLoad = (savedPreset && availablePresets.includes(savedPreset))
                    ? savedPreset
                    : availablePresets[0];

                loadPreset(presetToLoad, false, 'AUTO');
            }
        })
        .catch(() => {
            availablePresets = [];
            updatePresetButtons();
        });
}

greenCaption.addEventListener('input', () => autoResizeText(greenCaption));
orangeCaption.addEventListener('input', () => autoResizeText(orangeCaption));

setupTextFieldEvents(textHeader);
setupTextFieldEvents(textContent);
setupTextFieldEvents(greenCaption);
setupTextFieldEvents(orangeCaption);

if (panelMode === 'right') {
    window.addEventListener('message', (event) => {
        if (event.data.type === 'loadPreset' && event.data.preset) {
            loadPreset(event.data.preset, true, 'POSTMESSAGE');
        } else if (event.data.type === 'setTexts' && event.data.texts) {
            savedTexts = event.data.texts;
            applyTexts(savedTexts);
        } else if (event.data.type === 'loadImages' && event.data.images) {
            applyImages(event.data.images);
        }
    });
}

function applyTexts(texts) {
    if (!texts) return;

    if (texts.textHeader && textHeader) {
        textHeader.textContent = texts.textHeader;
    }
    if (texts.textContent && textContent) {
        textContent.textContent = texts.textContent;
    }
    if (texts.greenCaption && greenCaption) {
        greenCaption.textContent = texts.greenCaption;
    }
    if (texts.orangeCaption && orangeCaption) {
        orangeCaption.textContent = texts.orangeCaption;
    }
}

function applyImages(images) {
    if (!images) return;

    if (images.orangeBox && orangeBox) {
        const orangeImageUrl = `/api/thumbnail/event_categories/${encodeURIComponent(images.orangeBox)}`;
        orangeBox.style.backgroundImage = `url('${orangeImageUrl}')`;
        orangeBox.style.backgroundSize = 'cover';
        orangeBox.style.backgroundPosition = 'center';
        orangeBox.style.backgroundRepeat = 'no-repeat';
        orangeBox.dataset.imagePath = images.orangeBox;
    }

    if (images.greenBox && greenBox) {
        const greenImageUrl = `/api/thumbnail/event_categories/${encodeURIComponent(images.greenBox)}`;
        greenBox.style.backgroundImage = `url('${greenImageUrl}')`;
        greenBox.style.backgroundSize = 'cover';
        greenBox.style.backgroundPosition = 'center';
        greenBox.style.backgroundRepeat = 'no-repeat';
        greenBox.dataset.imagePath = images.greenBox;
    }
}
