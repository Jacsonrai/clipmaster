// State variables
let currentVideoId = null;
let currentVideoSource = 'youtube';
let currentClips = [];
let ytPlayer = null;
let playerCheckInterval = null;
let activePreviewClip = null;

// DOM Elements
const analyzeForm = document.getElementById('analyze-form');
const youtubeUrlInput = document.getElementById('youtube-url');
const customPromptInput = document.getElementById('custom-prompt');
const clearPromptBtn = document.getElementById('clear-prompt-btn');
const activePromptBanner = document.getElementById('active-prompt-banner');
const activePromptText = document.getElementById('active-prompt-text');
const editFocusBtn = document.getElementById('edit-focus-btn');
const analyzeBtn = document.getElementById('analyze-btn');
const analyzeSpinner = document.getElementById('analyze-spinner');
const btnText = analyzeBtn.querySelector('.btn-text');

const progressContainer = document.getElementById('progress-container');
const progressStageTitle = document.getElementById('progress-stage-title');
const progressPercent = document.getElementById('progress-percent');
const progressBarFill = document.getElementById('progress-bar-fill');
const progressDetail = document.getElementById('progress-detail');
const activityLogBox = document.getElementById('activity-log-box');
const logCountTag = document.getElementById('log-count');

const videoMetaSection = document.getElementById('video-meta-section');
const videoThumb = document.getElementById('video-thumb');
const videoTitle = document.getElementById('video-title');
const videoDurationBadge = document.getElementById('video-duration-badge');
const videoChannelBadge = document.getElementById('video-channel-badge');
const videoClipsCountBadge = document.getElementById('video-clips-count-badge');
const reanalyzeBtn = document.getElementById('reanalyze-btn');
const viewTranscriptBtn = document.getElementById('view-transcript-btn');

const playerSection = document.getElementById('player-section');
const localVideoPlayer = document.getElementById('local-video-player');
const ytPlayerContainer = document.getElementById('yt-player');
const playerClipTag = document.getElementById('player-clip-tag');
const playerTimeDisplay = document.getElementById('player-time-display');
const playCurrentBtn = document.getElementById('play-current-btn');
const stopPlayerBtn = document.getElementById('stop-player-btn');

const resultsSection = document.getElementById('results-section');
const clipsList = document.getElementById('clips-list');
const sortSelect = document.getElementById('sort-select');
const globalFormatSelect = document.getElementById('global-format-select');
const exportSelectedBtn = document.getElementById('export-selected-btn');
const exportCurrentBtn = document.getElementById('export-current-btn');
const saveSelectionsBtn = document.getElementById('save-selections-btn');

const transcriptModal = document.getElementById('transcript-modal');
const transcriptContent = document.getElementById('transcript-content');
const closeModalBtn = document.getElementById('close-modal-btn');
const systemStatusBadge = document.getElementById('system-status-badge');
const statusText = document.getElementById('status-text');

// Export Modal Elements
const exportModal = document.getElementById('export-modal');
const closeExportModalBtn = document.getElementById('close-export-modal-btn');
const exportDoneBtn = document.getElementById('export-done-btn');
const exportSpinnerContainer = document.getElementById('export-spinner-container');
const exportStatusMessage = document.getElementById('export-status-message');
const exportSuccessContainer = document.getElementById('export-success-container');
const exportFileTitle = document.getElementById('export-file-title');
const exportFileMeta = document.getElementById('export-file-meta');
const exportDownloadLink = document.getElementById('export-download-link');

// Watermark / Logo Elements
const enableLogoCheckbox = document.getElementById('enable-logo-checkbox');
const logoBadge = document.getElementById('logo-badge');
const watermarkControls = document.getElementById('watermark-controls');
const logoFileInput = document.getElementById('logo-file-input');
const uploadLogoBtn = document.getElementById('upload-logo-btn');
const logoPreviewBox = document.getElementById('logo-preview-box');
const logoPreviewImg = document.getElementById('logo-preview-img');
const removeLogoBtn = document.getElementById('remove-logo-btn');
const logoPositionSelect = document.getElementById('logo-position-select');
const logoOpacitySelect = document.getElementById('logo-opacity-select');

// Visual Hook & Captions Elements
const enableVisualHookCheckbox = document.getElementById('enable-visual-hook-checkbox');
const enableCaptionsCheckbox = document.getElementById('enable-captions-checkbox');
const visualHookControls = document.getElementById('visual-hook-controls');
const hookAccentColorSelect = document.getElementById('hook-accent-color-select');
const hookDurationSelect = document.getElementById('hook-duration-select');
const customHookTextInput = document.getElementById('custom-hook-text-input');

// Streamer Facecam Split-Screen Elements
const facecamSplitCard = document.getElementById('facecam-split-card');
const facecamPlacementSelect = document.getElementById('facecam-placement-select');
const facecamCornerSelect = document.getElementById('facecam-corner-select');
const facecamStatusBadge = document.getElementById('facecam-status-badge');

// Initialize on page load
document.addEventListener('DOMContentLoaded', () => {
    checkSystemHealth();
    initLogoSettings();
    setupEventListeners();
});

// Setup event listeners
function setupEventListeners() {
    analyzeForm.addEventListener('submit', handleFormSubmit);
    reanalyzeBtn.addEventListener('click', () => triggerAnalysis(true));
    sortSelect.addEventListener('change', handleSortChange);
    saveSelectionsBtn.addEventListener('click', handleSaveSelections);
    viewTranscriptBtn.addEventListener('click', openTranscriptModal);
    closeModalBtn.addEventListener('click', () => transcriptModal.classList.add('hidden'));

    playCurrentBtn.addEventListener('click', () => {
        if (currentVideoSource !== 'youtube' && localVideoPlayer) {
            localVideoPlayer.play();
        } else if (ytPlayer && typeof ytPlayer.playVideo === 'function') {
            ytPlayer.playVideo();
        }
    });

    stopPlayerBtn.addEventListener('click', () => {
        if (currentVideoSource !== 'youtube' && localVideoPlayer) {
            localVideoPlayer.pause();
        } else if (ytPlayer && typeof ytPlayer.pauseVideo === 'function') {
            ytPlayer.pauseVideo();
        }
    });

    if (exportSelectedBtn) {
        exportSelectedBtn.addEventListener('click', triggerBatchExport);
    }

    if (exportCurrentBtn) {
        exportCurrentBtn.addEventListener('click', () => {
            if (activePreviewClip) {
                triggerClipExport(activePreviewClip);
            } else if (currentClips && currentClips.length > 0) {
                triggerClipExport(currentClips[0]);
            } else {
                alert('No clip selected for export.');
            }
        });
    }

    if (closeExportModalBtn) closeExportModalBtn.addEventListener('click', closeExportModal);
    if (exportDoneBtn) exportDoneBtn.addEventListener('click', closeExportModal);

    // Watermark / Logo Listeners
    if (enableLogoCheckbox) {
        enableLogoCheckbox.addEventListener('change', (e) => {
            if (e.target.checked) {
                watermarkControls.classList.remove('hidden');
            } else {
                watermarkControls.classList.add('hidden');
            }
        });
    }

    if (uploadLogoBtn && logoFileInput) {
        uploadLogoBtn.addEventListener('click', () => logoFileInput.click());
        logoFileInput.addEventListener('change', handleLogoFileSelected);
    }

    if (removeLogoBtn) {
        removeLogoBtn.addEventListener('click', handleRemoveLogo);
    }

    // Visual Hook Overlay Listener
    if (enableVisualHookCheckbox && visualHookControls) {
        enableVisualHookCheckbox.addEventListener('change', (e) => {
            if (e.target.checked) {
                visualHookControls.classList.remove('hidden');
            } else {
                visualHookControls.classList.add('hidden');
            }
        });
    }

    // Format Selector / Facecam Split UI Listener
    if (globalFormatSelect) {
        globalFormatSelect.addEventListener('change', handleFormatChange);
    }
    if (facecamCornerSelect) {
        facecamCornerSelect.addEventListener('change', () => {
            if (globalFormatSelect && globalFormatSelect.value === 'facecam_split') {
                checkFacecamAvailability();
            }
        });
    }

    // Custom prompt preset chip buttons
    const presetChips = document.querySelectorAll('.preset-chip[data-preset]');
    presetChips.forEach(chip => {
        chip.addEventListener('click', () => {
            const presetVal = chip.getAttribute('data-preset');
            if (!customPromptInput) return;
            const current = customPromptInput.value.trim();
            if (!current) {
                customPromptInput.value = presetVal;
            } else if (!current.includes(presetVal)) {
                customPromptInput.value = current + '\n' + presetVal;
            }
            customPromptInput.focus();
            updateClearPromptBtn();
        });
    });

    if (customPromptInput) {
        customPromptInput.addEventListener('input', updateClearPromptBtn);
        updateClearPromptBtn();
    }

    if (clearPromptBtn) {
        clearPromptBtn.addEventListener('click', () => {
            if (customPromptInput) {
                customPromptInput.value = '';
                updateClearPromptBtn();
                customPromptInput.focus();
            }
        });
    }

    if (editFocusBtn) {
        editFocusBtn.addEventListener('click', () => {
            if (customPromptInput) {
                customPromptInput.scrollIntoView({ behavior: 'smooth', block: 'center' });
                customPromptInput.focus();
            }
        });
    }
}

function updateClearPromptBtn() {
    if (!clearPromptBtn || !customPromptInput) return;
    if (customPromptInput.value.trim().length > 0) {
        clearPromptBtn.classList.remove('hidden');
    } else {
        clearPromptBtn.classList.add('hidden');
    }
}

// Logo Management
async function initLogoSettings() {
    try {
        const resp = await fetch('/api/logo/status');
        if (resp.ok) {
            const data = await resp.json();
            if (data.has_logo && data.logo_url) {
                setLogoPreviewUI(data.logo_url);
                logoBadge.classList.remove('hidden');
            }
        }
    } catch (e) {
        console.warn('Could not check logo status:', e);
    }
}

function setLogoPreviewUI(logoUrl) {
    if (logoPreviewImg && logoPreviewBox) {
        logoPreviewImg.src = `${logoUrl}?t=${Date.now()}`;
        logoPreviewBox.classList.remove('hidden');
        if (uploadLogoBtn) uploadLogoBtn.textContent = '📁 Change Logo';
        if (enableLogoCheckbox) {
            enableLogoCheckbox.checked = true;
            watermarkControls.classList.remove('hidden');
        }
        if (logoBadge) logoBadge.classList.remove('hidden');
    }
}

async function handleLogoFileSelected(e) {
    const file = e.target.files && e.target.files[0];
    if (!file) return;

    const formData = new FormData();
    formData.append('file', file);

    try {
        const resp = await fetch('/api/logo/upload', {
            method: 'POST',
            body: formData,
        });

        if (resp.ok) {
            const data = await resp.json();
            setLogoPreviewUI(data.logo_url);
        } else {
            const err = await resp.json().catch(() => ({}));
            alert(`Failed to upload logo: ${err.detail || 'Upload error'}`);
        }
    } catch (err) {
        alert(`Error uploading logo: ${err.message}`);
    }
}

async function handleRemoveLogo() {
    try {
        const resp = await fetch('/api/logo/current', { method: 'DELETE' });
        if (resp.ok) {
            if (logoPreviewBox) logoPreviewBox.classList.add('hidden');
            if (uploadLogoBtn) uploadLogoBtn.textContent = '📁 Choose Logo (PNG/JPG)';
            if (logoFileInput) logoFileInput.value = '';
            if (logoBadge) logoBadge.classList.add('hidden');
            if (enableLogoCheckbox) enableLogoCheckbox.checked = false;
        }
    } catch (e) {
        console.error('Error removing logo:', e);
    }
}

// Health check
async function checkSystemHealth() {
    try {
        const resp = await fetch('/api/health');
        if (resp.ok) {
            const data = await resp.json();
            const ollamaStatus = data.ollama?.available ? `Ollama (${data.ollama.active_model})` : 'Ollama (offline)';
            const whisperStatus = `Whisper (${data.whisper?.model || 'base'})`;
            
            systemStatusBadge.className = 'status-badge online';
            statusText.textContent = `${whisperStatus} • ${ollamaStatus}`;
        } else {
            systemStatusBadge.className = 'status-badge offline';
            statusText.textContent = 'Backend Error';
        }
    } catch (err) {
        systemStatusBadge.className = 'status-badge offline';
        statusText.textContent = 'Server Unreachable';
    }
}

// Form submission
async function handleFormSubmit(e) {
    e.preventDefault();
    triggerAnalysis(false);
}

// Trigger Analysis pipeline with real-time server-sent events
async function triggerAnalysis(forceReanalyze = false) {
    const url = youtubeUrlInput.value.trim();
    if (!url) return;

    setLoadingState(true);
    resetProgressUI();

    const minDur = parseFloat(document.getElementById('min-duration').value) || 20;
    const prefMin = parseFloat(document.getElementById('pref-min-duration').value) || 30;
    const prefMax = parseFloat(document.getElementById('pref-max-duration').value) || 60;
    const maxDur = parseFloat(document.getElementById('max-duration').value) || 90;
    const modelName = document.getElementById('model-name').value.trim() || undefined;
    const videoLanguageEl = document.getElementById('video-language');
    const videoLanguage = videoLanguageEl ? videoLanguageEl.value : 'auto';
    const analysisModeEl = document.getElementById('analysis-mode');
    const analysisMode = analysisModeEl ? analysisModeEl.value : 'speech';
    const customPrompt = customPromptInput ? customPromptInput.value.trim() : '';

    try {
        // Start background job on server
        const startResp = await fetch('/api/analyze/start', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                url: url,
                custom_prompt: customPrompt || null,
                language: videoLanguage,
                analysis_mode: analysisMode,
                min_duration: minDur,
                max_duration: maxDur,
                preferred_min: prefMin,
                preferred_max: prefMax,
                model_name: modelName,
                force_reanalyze: forceReanalyze
            })
        });

        if (!startResp.ok) {
            const err = await startResp.json().catch(() => ({}));
            throw new Error(err.detail || 'Could not start analysis job');
        }

        const { job_id } = await startResp.json();

        // Listen for live Server-Sent Events (SSE)
        listenToJobProgress(job_id);

    } catch (error) {
        alert(`Error starting analysis: ${error.message}`);
        progressContainer.classList.add('hidden');
        setLoadingState(false);
    }
}

function resetProgressUI() {
    progressContainer.classList.remove('hidden');
    progressStageTitle.textContent = 'Connecting...';
    progressPercent.textContent = '0%';
    progressBarFill.style.width = '0%';
    progressDetail.textContent = 'Connecting to backend...';
    activityLogBox.innerHTML = '';
    logCountTag.textContent = '0 events';
}

function listenToJobProgress(jobId) {
    const eventSource = new EventSource(`/api/analyze/stream/${jobId}`);
    let completed = false;

    eventSource.onmessage = (event) => {
        try {
            const data = JSON.parse(event.data);
            
            // Update UI elements
            progressStageTitle.textContent = data.stage;
            progressPercent.textContent = `${data.percent}%`;
            progressBarFill.style.width = `${data.percent}%`;
            progressDetail.textContent = data.detail;

            // Render live logs
            if (Array.isArray(data.logs)) {
                logCountTag.textContent = `${data.logs.length} events`;
                activityLogBox.innerHTML = '';
                data.logs.forEach(item => {
                    const line = document.createElement('div');
                    line.className = 'log-entry';
                    line.innerHTML = `
                        <span class="log-time">[${escapeHtml(item.time)}]</span>
                        <span class="log-icon">${item.icon || 'ℹ️'}</span>
                        <span class="log-text">${escapeHtml(item.text)}</span>
                    `;
                    activityLogBox.appendChild(line);
                });
                activityLogBox.scrollTop = activityLogBox.scrollHeight;
            }

            if (data.status === 'completed' && data.result) {
                completed = true;
                eventSource.close();
                setLoadingState(false);
                setTimeout(() => {
                    renderAnalysisResults(data.result);
                }, 400);
            } else if (data.status === 'failed') {
                eventSource.close();
                setLoadingState(false);
                alert(`Analysis failed: ${data.error || 'Unknown error'}`);
            }
        } catch (err) {
            console.error('Error parsing SSE event:', err);
        }
    };

    eventSource.onerror = (err) => {
        console.warn('EventSource disconnected, falling back to polling...', err);
        eventSource.close();
        if (!completed) {
            pollJobProgress(jobId);
        }
    };
}

// Fallback polling if SSE is interrupted
async function pollJobProgress(jobId) {
    const interval = setInterval(async () => {
        try {
            const resp = await fetch(`/api/analyze/progress/${jobId}`);
            if (!resp.ok) return;
            const data = await resp.json();

            progressStageTitle.textContent = data.stage;
            progressPercent.textContent = `${data.percent}%`;
            progressBarFill.style.width = `${data.percent}%`;
            progressDetail.textContent = data.detail;

            if (data.status === 'completed' && data.result) {
                clearInterval(interval);
                setLoadingState(false);
                renderAnalysisResults(data.result);
            } else if (data.status === 'failed') {
                clearInterval(interval);
                setLoadingState(false);
                alert(`Analysis failed: ${data.error}`);
            }
        } catch (e) {
            console.error('Polling error:', e);
        }
    }, 1000);
}

function setLoadingState(loading) {
    if (loading) {
        analyzeBtn.disabled = true;
        analyzeSpinner.classList.remove('hidden');
        btnText.textContent = 'Analyzing...';
    } else {
        analyzeBtn.disabled = false;
        analyzeSpinner.classList.add('hidden');
        btnText.textContent = 'Analyze Video';
    }
}

// Render Results
function renderAnalysisResults(result) {
    currentVideoId = result.video_id;
    currentVideoSource = (result.metadata && result.metadata.source) ? result.metadata.source : 'youtube';
    currentClips = result.clips;

    // Populate Metadata Card
    const meta = result.metadata;
    videoThumb.src = meta.thumbnail || '';
    videoTitle.textContent = meta.title;
    videoDurationBadge.textContent = `⏱️ Duration: ${formatTime(meta.duration)}`;
    const sourceBadge = currentVideoSource === 'facebook' ? '📘 Facebook • ' : '';
    const modeBadge = result.analysis_mode === 'music' ? '🎵 Music Mode • ' : '';
    videoChannelBadge.textContent = `${sourceBadge}${modeBadge}👤 ${meta.channel || 'Creator'}`;
    videoClipsCountBadge.textContent = `✨ ${result.total_clips} Clips Suggested`;
    videoMetaSection.classList.remove('hidden');

    // Init Preview Player (YouTube IFrame for YouTube, HTML5 <video> for Facebook)
    initPreviewPlayer(currentVideoId, currentVideoSource);
    playerSection.classList.remove('hidden');

    // Display Active Prompt Banner if focus prompt was used
    if (result.custom_prompt && result.custom_prompt.trim()) {
        if (activePromptText) activePromptText.textContent = result.custom_prompt.trim();
        if (activePromptBanner) activePromptBanner.classList.remove('hidden');
        if (customPromptInput && !customPromptInput.value.trim()) {
            customPromptInput.value = result.custom_prompt.trim();
            updateClearPromptBtn();
        }
    } else {
        if (activePromptBanner) activePromptBanner.classList.add('hidden');
    }

    // Render Clips
    renderClipsGrid();
    resultsSection.classList.remove('hidden');
    handleFormatChange();
}

function renderClipsGrid() {
    clipsList.innerHTML = '';

    if (!currentClips || currentClips.length === 0) {
        clipsList.innerHTML = '<p class="text-secondary">No clips met the criteria for this segment.</p>';
        return;
    }

    currentClips.forEach((clip, index) => {
        const card = document.createElement('div');
        card.className = `clip-card ${clip.selected ? 'selected' : ''}`;
        card.id = `card-${clip.id}`;

        let scoreClass = 'score-high';
        if (clip.viral_score < 80) scoreClass = 'score-medium';
        if (clip.viral_score < 70) scoreClass = 'score-low';

        card.innerHTML = `
            <div class="clip-card-header">
                <label class="clip-checkbox-wrap">
                    <input type="checkbox" class="clip-checkbox" ${clip.selected ? 'checked' : ''} data-id="${clip.id}">
                    <span class="clip-rank-num">#${index + 1}</span>
                </label>
                <div style="flex: 1;">
                    <input type="text" class="clip-title-input" value="${escapeHtml(clip.title)}" data-id="${clip.id}" title="Click to edit title">
                </div>
                <span class="clip-score-pill ${scoreClass}">
                    🔥 ${clip.viral_score.toFixed(1)}
                </span>
            </div>

            <div class="clip-hook-box">
                <span class="clip-hook-label">Hook (${clip.category}):</span>
                <span class="clip-hook-text">"${escapeHtml(clip.hook)}"</span>
            </div>

            <div class="clip-seo-box">
                <div class="seo-title-row">
                    <span class="seo-label">🌟 Best Title:</span>
                    <span class="seo-best-title" id="best-title-${clip.id}">${escapeHtml(clip.best_title || clip.title)}</span>
                    <div class="seo-actions-group">
                        <button class="btn btn-xs btn-secondary use-title-btn" data-id="${clip.id}" title="Apply this recommended title to your clip">
                            ✍️ Use Title
                        </button>
                        <button class="btn btn-xs btn-secondary copy-title-btn" data-id="${clip.id}" title="Copy recommended title to clipboard">
                            📋 Copy
                        </button>
                    </div>
                </div>

                <div class="seo-keywords-row">
                    <div class="keywords-header">
                        <span class="seo-label">🔍 Frequently Searched Keywords:</span>
                        <button class="btn btn-xs btn-secondary copy-keywords-btn" data-id="${clip.id}" title="Copy all keywords as tags">
                            📋 Copy All Tags
                        </button>
                    </div>
                    <div class="keywords-tags-cloud">
                        ${(clip.search_keywords && clip.search_keywords.length > 0 ? clip.search_keywords : ['shorts', 'viral', 'video']).map(kw => `
                            <span class="keyword-pill" data-keyword="${escapeHtml(kw)}" title="Click to copy this keyword">
                                #${escapeHtml(kw)}
                            </span>
                        `).join('')}
                    </div>
                </div>
            </div>

            <div class="clip-controls-row">
                <div class="timestamp-editor">
                    <label>Start:</label>
                    <input type="text" class="time-input start-input" value="${formatTime(clip.start_time)}" data-id="${clip.id}">
                    <label>End:</label>
                    <input type="text" class="time-input end-input" value="${formatTime(clip.end_time)}" data-id="${clip.id}">
                    <span class="duration-pill" id="dur-${clip.id}">${clip.duration.toFixed(1)}s</span>
                </div>

                <div class="clip-card-actions">
                    <button class="btn btn-sm btn-primary preview-clip-btn" data-id="${clip.id}">
                        ▶ Preview
                    </button>
                    <button class="btn btn-sm btn-success export-clip-btn" data-id="${clip.id}" title="Export and download this clip as MP4">
                        📥 Export MP4
                    </button>
                </div>
            </div>

            <details class="transcript-accordion">
                <summary>📝 Spoken Transcript & AI Editorial Reasoning</summary>
                <div class="transcript-snippet">
                    <p><strong>Reason:</strong> ${escapeHtml(clip.reason)}</p>
                    <p style="margin-top: 6px;"><strong>Transcript:</strong> "${escapeHtml(clip.transcript_text)}"</p>
                </div>
            </details>
        `;

        clipsList.appendChild(card);
    });

    attachClipCardListeners();
}

function attachClipCardListeners() {
    // Checkboxes
    document.querySelectorAll('.clip-checkbox').forEach(cb => {
        cb.addEventListener('change', (e) => {
            const id = e.target.getAttribute('data-id');
            const clip = currentClips.find(c => c.id === id);
            if (clip) {
                clip.selected = e.target.checked;
                const card = document.getElementById(`card-${id}`);
                if (card) {
                    if (clip.selected) card.classList.add('selected');
                    else card.classList.remove('selected');
                }
            }
        });
    });

    // Title editing
    document.querySelectorAll('.clip-title-input').forEach(input => {
        input.addEventListener('change', (e) => {
            const id = e.target.getAttribute('data-id');
            const clip = currentClips.find(c => c.id === id);
            if (clip) clip.title = e.target.value.trim();
        });
    });

    // Timestamp editing
    document.querySelectorAll('.time-input').forEach(input => {
        input.addEventListener('change', (e) => {
            const id = e.target.getAttribute('data-id');
            const clip = currentClips.find(c => c.id === id);
            if (!clip) return;

            const card = document.getElementById(`card-${id}`);
            const startStr = card.querySelector('.start-input').value;
            const endStr = card.querySelector('.end-input').value;

            const newStart = parseTimeString(startStr);
            const newEnd = parseTimeString(endStr);

            if (newEnd > newStart) {
                clip.start_time = newStart;
                clip.end_time = newEnd;
                clip.duration = Math.round((newEnd - newStart) * 10) / 10;
                document.getElementById(`dur-${id}`).textContent = `${clip.duration.toFixed(1)}s`;
            } else {
                alert('End time must be greater than start time');
                e.target.value = formatTime(e.target.classList.contains('start-input') ? clip.start_time : clip.end_time);
            }
        });
    });

    // Preview Buttons
    document.querySelectorAll('.preview-clip-btn').forEach(btn => {
        btn.addEventListener('click', (e) => {
            const id = e.currentTarget.getAttribute('data-id');
            const clip = currentClips.find(c => c.id === id);
            if (clip) playClipSegment(clip);
        });
    });

    // Export Clip Buttons
    document.querySelectorAll('.export-clip-btn').forEach(btn => {
        btn.addEventListener('click', (e) => {
            const id = e.currentTarget.getAttribute('data-id');
            const clip = currentClips.find(c => c.id === id);
            if (clip) triggerClipExport(clip);
        });
    });

    // Use Recommended Title Button
    document.querySelectorAll('.use-title-btn').forEach(btn => {
        btn.addEventListener('click', (e) => {
            const id = e.currentTarget.getAttribute('data-id');
            const clip = currentClips.find(c => c.id === id);
            if (clip && clip.best_title) {
                clip.title = clip.best_title;
                const card = document.getElementById(`card-${id}`);
                if (card) {
                    const titleInput = card.querySelector('.clip-title-input');
                    if (titleInput) {
                        titleInput.value = clip.best_title;
                        titleInput.classList.add('highlight-flash');
                        setTimeout(() => titleInput.classList.remove('highlight-flash'), 1000);
                    }
                }
                const originalText = btn.innerHTML;
                btn.textContent = 'Applied! ✅';
                setTimeout(() => { btn.innerHTML = originalText; }, 1500);
            }
        });
    });

    // Copy Recommended Title Button
    document.querySelectorAll('.copy-title-btn').forEach(btn => {
        btn.addEventListener('click', (e) => {
            const id = e.currentTarget.getAttribute('data-id');
            const clip = currentClips.find(c => c.id === id);
            const textToCopy = clip ? (clip.best_title || clip.title) : '';
            if (textToCopy) {
                copyTextToClipboard(textToCopy);
                const originalText = btn.innerHTML;
                btn.textContent = 'Copied! ✅';
                setTimeout(() => { btn.innerHTML = originalText; }, 1500);
            }
        });
    });

    // Copy All Keywords Button
    document.querySelectorAll('.copy-keywords-btn').forEach(btn => {
        btn.addEventListener('click', (e) => {
            const id = e.currentTarget.getAttribute('data-id');
            const clip = currentClips.find(c => c.id === id);
            if (clip && clip.search_keywords && clip.search_keywords.length > 0) {
                const tagsText = clip.search_keywords.join(', ');
                copyTextToClipboard(tagsText);
                const originalText = btn.innerHTML;
                btn.textContent = 'Tags Copied! ✅';
                setTimeout(() => { btn.innerHTML = originalText; }, 1500);
            }
        });
    });

    // Individual Keyword Pill click to copy
    document.querySelectorAll('.keyword-pill').forEach(pill => {
        pill.addEventListener('click', (e) => {
            const kw = e.currentTarget.getAttribute('data-keyword');
            if (kw) {
                copyTextToClipboard(kw);
                const prev = pill.textContent;
                pill.textContent = 'Copied!';
                pill.classList.add('copied');
                setTimeout(() => {
                    pill.textContent = prev;
                    pill.classList.remove('copied');
                }, 1200);
            }
        });
    });
}

// Preview Player integration (YouTube IFrame or Local HTML5 <video> for Facebook)
function initPreviewPlayer(videoId, source) {
    if (playerCheckInterval) clearInterval(playerCheckInterval);

    if (source !== 'youtube' && localVideoPlayer) {
        if (ytPlayer && typeof ytPlayer.pauseVideo === 'function') {
            try { ytPlayer.pauseVideo(); } catch (e) {}
        }
        const ytEl = document.getElementById('yt-player');
        if (ytEl) ytEl.classList.add('hidden');
        localVideoPlayer.classList.remove('hidden');
        localVideoPlayer.src = `/api/video/${encodeURIComponent(videoId)}/stream`;
        localVideoPlayer.load();
        return;
    }

    if (localVideoPlayer) {
        localVideoPlayer.pause();
        localVideoPlayer.classList.add('hidden');
    }
    const ytEl = document.getElementById('yt-player');
    if (ytEl) ytEl.classList.remove('hidden');
    initYouTubePlayer(videoId);
}

// YouTube Player integration
function initYouTubePlayer(videoId) {
    if (ytPlayer && typeof ytPlayer.loadVideoById === 'function') {
        ytPlayer.loadVideoById(videoId);
        return;
    }

    if (typeof YT === 'undefined' || typeof YT.Player === 'undefined') {
        window.onYouTubeIframeAPIReady = () => {
            initYouTubePlayer(videoId);
        };
        return;
    }

    try {
        ytPlayer = new YT.Player('yt-player', {
            height: '100%',
            width: '100%',
            videoId: videoId,
            playerVars: {
                'playsinline': 1,
                'rel': 0,
                'modestbranding': 1
            },
            events: {
                'onReady': () => console.log('YouTube Player is ready'),
                'onStateChange': onPlayerStateChange
            }
        });
    } catch (err) {
        console.warn('Could not initialize YouTube Player:', err);
    }
}

function playClipSegment(clip) {
    activePreviewClip = clip;
    playerClipTag.textContent = `Previewing: "${clip.title}" (${clip.duration.toFixed(1)}s)`;

    // Scroll smoothly to player
    playerSection.scrollIntoView({ behavior: 'smooth', block: 'center' });

    if (currentVideoSource !== 'youtube' && localVideoPlayer) {
        localVideoPlayer.currentTime = clip.start_time;
        localVideoPlayer.play().catch(err => console.warn('Local video play error:', err));
        startPlaybackMonitoring(clip.end_time);
        return;
    }

    if (!ytPlayer || typeof ytPlayer.seekTo !== 'function') {
        alert('Player is still loading. Please try again in a moment.');
        return;
    }

    ytPlayer.seekTo(clip.start_time, true);
    ytPlayer.playVideo();

    startPlaybackMonitoring(clip.end_time);
}

function startPlaybackMonitoring(endTime) {
    if (playerCheckInterval) clearInterval(playerCheckInterval);

    playerCheckInterval = setInterval(() => {
        if (currentVideoSource !== 'youtube' && localVideoPlayer) {
            const curTime = localVideoPlayer.currentTime || 0;
            playerTimeDisplay.textContent = `${formatTime(curTime)} / ${formatTime(endTime)}`;
            if (curTime >= endTime) {
                localVideoPlayer.pause();
                clearInterval(playerCheckInterval);
                playerClipTag.textContent = 'Preview finished.';
            }
            return;
        }

        if (!ytPlayer || typeof ytPlayer.getCurrentTime !== 'function') return;

        const curTime = ytPlayer.getCurrentTime();
        playerTimeDisplay.textContent = `${formatTime(curTime)} / ${formatTime(endTime)}`;

        if (curTime >= endTime) {
            ytPlayer.pauseVideo();
            clearInterval(playerCheckInterval);
            playerClipTag.textContent = 'Preview finished.';
        }
    }, 250);
}

function onPlayerStateChange(event) {
    if (event.data === YT.PlayerState.PAUSED || event.data === YT.PlayerState.ENDED) {
        if (playerCheckInterval) clearInterval(playerCheckInterval);
    }
}

// Sort handlers
function handleSortChange(e) {
    const sortBy = e.target.value;
    if (sortBy === 'score') {
        currentClips.sort((a, b) => b.viral_score - a.viral_score);
    } else if (sortBy === 'time') {
        currentClips.sort((a, b) => a.start_time - b.start_time);
    } else if (sortBy === 'duration') {
        currentClips.sort((a, b) => a.duration - b.duration);
    }
    renderClipsGrid();
}

// Save Selections
async function handleSaveSelections() {
    if (!currentVideoId || !currentClips) return;

    try {
        const resp = await fetch(`/api/analyses/${currentVideoId}/save`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                video_id: currentVideoId,
                clips: currentClips
            })
        });

        if (resp.ok) {
            const selectedCount = currentClips.filter(c => c.selected).length;
            alert(`Successfully saved ${selectedCount} selected clip(s) to local storage!`);
        } else {
            alert('Failed to save selections.');
        }
    } catch (e) {
        alert(`Error saving selections: ${e.message}`);
    }
}

// Transcript Modal
async function openTranscriptModal() {
    if (!currentVideoId) return;
    transcriptContent.textContent = 'Loading full transcript...';
    transcriptModal.classList.remove('hidden');

    try {
        const resp = await fetch(`/api/transcript/${currentVideoId}`);
        if (resp.ok) {
            const data = await resp.json();
            const lines = (data.segments || []).map(s => 
                `[${formatTime(s.start)} - ${formatTime(s.end)}] ${s.text}`
            );
            transcriptContent.textContent = lines.join('\n\n') || 'No transcript text available.';
        } else {
            transcriptContent.textContent = 'Failed to load transcript.';
        }
    } catch (e) {
        transcriptContent.textContent = `Error loading transcript: ${e.message}`;
    }
}

// Helper copy and time formatters
function copyTextToClipboard(text) {
    if (!text) return;
    if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
        navigator.clipboard.writeText(text).catch(err => {
            console.warn('Clipboard write failed, using fallback:', err);
            fallbackCopyText(text);
        });
    } else {
        fallbackCopyText(text);
    }
}

function fallbackCopyText(text) {
    const textArea = document.createElement('textarea');
    textArea.value = text;
    textArea.style.position = 'fixed';
    textArea.style.top = '0';
    textArea.style.left = '0';
    textArea.style.opacity = '0';
    document.body.appendChild(textArea);
    textArea.focus();
    textArea.select();
    try {
        document.execCommand('copy');
    } catch (err) {
        console.error('Fallback copy error:', err);
    }
    document.body.removeChild(textArea);
}

function formatTime(seconds) {
    seconds = Math.max(0, Math.floor(seconds || 0));
    const mins = Math.floor(seconds / 60);
    const secs = seconds % 60;
    return `${mins}:${secs < 10 ? '0' : ''}${secs}`;
}

function parseTimeString(str) {
    str = String(str).trim();
    if (str.includes(':')) {
        const parts = str.split(':').map(Number);
        if (parts.length === 2) return parts[0] * 60 + parts[1];
        if (parts.length === 3) return parts[0] * 3600 + parts[1] * 60 + parts[2];
    }
    return parseFloat(str) || 0;
}

function escapeHtml(str) {
    if (!str) return '';
    return str
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#039;");
}

// Export Operations
function formatLabel(type) {
    if (type === 'shorts_vertical') return 'Shorts 9:16 (Blur BG)';
    if (type === 'facecam_split') return 'Shorts 9:16 (Facecam Split)';
    if (type === 'crop_vertical') return 'Shorts 9:16 (Crop)';
    if (type === 'original') return 'Original 16:9';
    return type;
}

function handleFormatChange() {
    if (!globalFormatSelect || !facecamSplitCard) return;
    if (globalFormatSelect.value === 'facecam_split') {
        facecamSplitCard.classList.remove('hidden');
        checkFacecamAvailability();
    } else {
        facecamSplitCard.classList.add('hidden');
    }
}

async function checkFacecamAvailability() {
    if (!currentVideoId || !facecamStatusBadge) return;
    const corner = facecamCornerSelect ? facecamCornerSelect.value : 'auto';
    if (corner !== 'auto') {
        facecamStatusBadge.className = 'badge-subtle badge-info';
        facecamStatusBadge.textContent = `Manual Crop: ${corner.replace('_', ' ')}`;
        return;
    }

    facecamStatusBadge.className = 'badge-subtle badge-muted';
    facecamStatusBadge.textContent = 'Checking facecam...';
    try {
        const resp = await fetch(`/api/video/${currentVideoId}/detect-facecam?corner=${encodeURIComponent(corner)}`);
        if (!resp.ok) return;
        const data = await resp.json();
        if (!data.video_available) {
            facecamStatusBadge.className = 'badge-subtle badge-info';
            facecamStatusBadge.textContent = 'Auto-detects on export';
        } else if (data.detected) {
            facecamStatusBadge.className = 'badge-subtle';
            facecamStatusBadge.textContent = `Facecam Detected (${data.position_label.replace('_', ' ')})`;
        } else {
            facecamStatusBadge.className = 'badge-subtle badge-muted';
            facecamStatusBadge.textContent = 'No PiP Facecam (will use Blur BG)';
        }
    } catch (e) {
        facecamStatusBadge.className = 'badge-subtle badge-muted';
        facecamStatusBadge.textContent = 'Auto-detects on export';
    }
}

function openExportModal(titleText, statusMsg) {
    if (!exportModal) return;
    exportModal.classList.remove('hidden');
    exportSpinnerContainer.classList.remove('hidden');
    exportSuccessContainer.classList.add('hidden');
    if (titleText) document.getElementById('export-modal-title').textContent = titleText;
    if (statusMsg) exportStatusMessage.textContent = statusMsg;
}

function closeExportModal() {
    if (exportModal) exportModal.classList.add('hidden');
}

function showExportSuccess({ title, meta, downloadUrl, fileName }) {
    if (!exportModal) return;
    exportSpinnerContainer.classList.add('hidden');
    exportSuccessContainer.classList.remove('hidden');

    exportFileTitle.textContent = title;
    exportFileMeta.textContent = meta;
    exportDownloadLink.href = downloadUrl;
    exportDownloadLink.setAttribute('download', fileName);
}

function triggerBrowserDownload(url, filename) {
    const a = document.createElement('a');
    a.href = url;
    a.download = filename || 'clip.mp4';
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
}

async function triggerClipExport(clip) {
    if (!currentVideoId || !clip) {
        alert('Please select a video clip to export.');
        return;
    }

    const formatType = globalFormatSelect ? globalFormatSelect.value : 'shorts_vertical';
    const facecamPlacement = facecamPlacementSelect ? facecamPlacementSelect.value : 'top';
    const facecamCorner = facecamCornerSelect ? facecamCornerSelect.value : 'auto';
    const useLogo = enableLogoCheckbox ? enableLogoCheckbox.checked : false;
    const logoPos = logoPositionSelect ? logoPositionSelect.value : 'top_right';
    const logoOpacity = logoOpacitySelect ? parseFloat(logoOpacitySelect.value) : 0.9;
    const useVisualHook = enableVisualHookCheckbox ? enableVisualHookCheckbox.checked : false;
    const hookAccentColor = hookAccentColorSelect ? hookAccentColorSelect.value : 'yellow';
    const hookDuration = hookDurationSelect ? parseFloat(hookDurationSelect.value) : 3.8;
    const customHookText = customHookTextInput ? customHookTextInput.value.trim() : '';
    const useCaptions = enableCaptionsCheckbox ? enableCaptionsCheckbox.checked : false;

    const extras = [];
    if (useLogo) extras.push('Logo');
    if (useVisualHook) extras.push('Visual Hook');
    if (useCaptions) extras.push('Captions');
    const extrasMsg = extras.length ? ` with ${extras.join(' + ')}` : '';
    openExportModal(`🎬 Exporting "${clip.title}"`, `Rendering ${clip.duration.toFixed(1)}s clip${extrasMsg} with FFmpeg (${formatLabel(formatType)})...`);

    try {
        const resp = await fetch('/api/clips/export', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                video_id: currentVideoId,
                clip_id: clip.id,
                start_time: clip.start_time,
                end_time: clip.end_time,
                title: clip.title,
                format_type: formatType,
                facecam_placement: facecamPlacement,
                facecam_corner: facecamCorner,
                use_logo: useLogo,
                logo_position: logoPos,
                logo_opacity: logoOpacity,
                use_visual_hook: useVisualHook,
                hook_text: customHookText || null,
                hook_accent_color: hookAccentColor,
                hook_duration: hookDuration,
                use_captions: useCaptions
            })
        });

        if (!resp.ok) {
            const err = await resp.json().catch(() => ({}));
            throw new Error(err.detail || 'Clip export failed');
        }

        const data = await resp.json();
        const logoMeta = data.has_logo ? ' • 🏷️ Logo' : '';
        const hookMeta = data.has_visual_hook ? ' • ✨ Visual Hook' : '';
        const capMeta = data.has_captions ? ' • 💬 Captions' : '';
        const camMeta = data.facecam_detected
            ? ` • 🎭 Facecam ${data.facecam_placement === 'bottom' ? 'Bottom' : 'Top'}`
            : (data.requested_format === 'facecam_split' ? ' • ℹ️ No facecam found (Blur BG used)' : '');
        showExportSuccess({
            title: `✅ "${data.title || 'Clip'}" Exported!`,
            meta: `Duration: ${data.duration}s • Size: ${data.size_mb} MB • Format: ${formatLabel(data.format_type)}${camMeta}${logoMeta}${hookMeta}${capMeta}`,
            downloadUrl: data.download_url,
            fileName: data.file_name
        });

        triggerBrowserDownload(data.download_url, data.file_name);

    } catch (err) {
        alert(`Export failed: ${err.message}`);
        closeExportModal();
    }
}

async function triggerBatchExport() {
    if (!currentVideoId || !currentClips || currentClips.length === 0) {
        alert('No clips available to export.');
        return;
    }

    const selectedClips = currentClips.filter(c => c.selected);
    const targetClips = selectedClips.length > 0 ? selectedClips : currentClips;
    const clipIds = targetClips.map(c => c.id);
    const formatType = globalFormatSelect ? globalFormatSelect.value : 'shorts_vertical';
    const facecamPlacement = facecamPlacementSelect ? facecamPlacementSelect.value : 'top';
    const facecamCorner = facecamCornerSelect ? facecamCornerSelect.value : 'auto';
    const useLogo = enableLogoCheckbox ? enableLogoCheckbox.checked : false;
    const logoPos = logoPositionSelect ? logoPositionSelect.value : 'top_right';
    const logoOpacity = logoOpacitySelect ? parseFloat(logoOpacitySelect.value) : 0.9;
    const useVisualHook = enableVisualHookCheckbox ? enableVisualHookCheckbox.checked : false;
    const hookAccentColor = hookAccentColorSelect ? hookAccentColorSelect.value : 'yellow';
    const hookDuration = hookDurationSelect ? parseFloat(hookDurationSelect.value) : 3.8;
    const useCaptions = enableCaptionsCheckbox ? enableCaptionsCheckbox.checked : false;

    const extras = [];
    if (useLogo) extras.push('Logo');
    if (useVisualHook) extras.push('Visual Hook');
    if (useCaptions) extras.push('Captions');
    const extrasMsg = extras.length ? ` with ${extras.join(' + ')}` : '';
    openExportModal(`📦 Exporting ${targetClips.length} Clip(s)`, `Processing ${targetClips.length} clips${extrasMsg} with FFmpeg and creating ZIP archive...`);

    try {
        const resp = await fetch('/api/clips/export-batch', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                video_id: currentVideoId,
                format_type: formatType,
                facecam_placement: facecamPlacement,
                facecam_corner: facecamCorner,
                clip_ids: clipIds,
                use_logo: useLogo,
                logo_position: logoPos,
                logo_opacity: logoOpacity,
                use_visual_hook: useVisualHook,
                hook_accent_color: hookAccentColor,
                hook_duration: hookDuration,
                use_captions: useCaptions
            })
        });

        if (!resp.ok) {
            const err = await resp.json().catch(() => ({}));
            throw new Error(err.detail || 'Batch export failed');
        }

        const data = await resp.json();
        showExportSuccess({
            title: `✅ ${data.total_exported} Clips Exported!`,
            meta: `ZIP Archive: ${data.zip_name} • Size: ${data.zip_size_mb} MB • Format: ${formatLabel(data.format_type)}`,
            downloadUrl: data.zip_download_url,
            fileName: data.zip_name
        });

        triggerBrowserDownload(data.zip_download_url, data.zip_name);

    } catch (err) {
        alert(`Batch export failed: ${err.message}`);
        closeExportModal();
    }
}
