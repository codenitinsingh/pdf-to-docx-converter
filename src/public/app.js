const dropZone = document.getElementById('dropZone');
const fileInput = document.getElementById('fileInput');
const fileMeta = document.getElementById('fileMeta');
const deviceBadge = document.getElementById('deviceBadge');
const ocrMode = document.getElementById('ocrMode');
const convertForm = document.getElementById('convertForm');
const convertBtn = document.getElementById('convertBtn');
const resetBtn = document.getElementById('resetBtn');
const passwordSection = document.getElementById('passwordSection');
const pdfPassword = document.getElementById('pdfPassword');
const progressWrap = document.getElementById('progressWrap');
const progressLabel = document.getElementById('progressLabel');
const progressPct = document.getElementById('progressPct');
const progressBar = document.getElementById('progressBar');
const alertBox = document.getElementById('alertBox');

let selectedFile = null;
let activeStream = null;

function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function showAlert(type, message) {
  alertBox.className = `alert ${type}`;
  alertBox.textContent = message;
  alertBox.hidden = false;
}

function hideAlert() {
  alertBox.hidden = true;
  alertBox.textContent = '';
}

function setProgress(percent, label) {
  progressWrap.hidden = false;
  progressBar.classList.remove('indeterminate');
  progressBar.style.width = `${percent}%`;
  progressPct.textContent = `${percent}%`;
  progressLabel.textContent = label;
}

function setSelectedFile(file) {
  hideAlert();
  if (!file) return;
  if (!file.name.toLowerCase().endsWith('.pdf')) {
    selectedFile = null;
    convertBtn.disabled = true;
    showAlert('error', 'Unsupported file selected. Please choose a .pdf document.');
    return;
  }
  selectedFile = file;
  fileMeta.textContent = `Selected: ${file.name} (${formatBytes(file.size)})`;
  convertBtn.disabled = false;
  resetBtn.hidden = false;
}

function resetUI() {
  if (activeStream) {
    activeStream.close();
    activeStream = null;
  }
  selectedFile = null;
  fileInput.value = '';
  pdfPassword.value = '';
  fileMeta.textContent = 'Supports scanned & digital Hindi/English PDFs (up to 50 MB)';
  convertBtn.disabled = true;
  resetBtn.hidden = true;
  progressWrap.hidden = true;
  progressBar.classList.remove('indeterminate');
  progressBar.style.width = '0%';
  hideAlert();
}

async function loadHardwareBadge() {
  try {
    const res = await fetch('/health', { cache: 'no-store' });
    if (!res.ok) return;
    const data = await res.json();
    if (data.deviceLabel) {
      deviceBadge.textContent = `100% Offline • ${data.deviceLabel}`;
    }
  } catch (_) {
    // keep default label
  }
}

async function downloadCompletedJob(jobId, snapshot) {
  const res = await fetch(`/api/jobs/${jobId}/download`);
  if (!res.ok) {
    throw new Error(`Failed to download converted file (HTTP ${res.status}).`);
  }
  const blob = await res.blob();
  const outName = snapshot.downloadName || 'converted.docx';
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = outName;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);

  setProgress(100, 'Completed');
  const ocrNote = snapshot.ocrPages > 0
    ? `${snapshot.ocrPages} OCR page(s) via ${snapshot.deviceLabel}`
    : `${snapshot.pageCount} digital page(s)`;
  showAlert(
    'success',
    `Downloaded ${outName} (${snapshot.pageCount} page(s), ${ocrNote}, ${formatBytes(blob.size)}). Temporary files deleted.`
  );
}

function trackJobProgress(jobId) {
  return new Promise((resolve, reject) => {
    const es = new EventSource(`/api/jobs/${jobId}/progress`);
    activeStream = es;

    es.onmessage = async (event) => {
      try {
        const snap = JSON.parse(event.data);
        setProgress(snap.percent || 10, snap.message || 'Processing...');

        if (snap.status === 'completed') {
          es.close();
          activeStream = null;
          await downloadCompletedJob(jobId, snap);
          resolve();
        } else if (snap.status === 'failed') {
          es.close();
          activeStream = null;
          if (snap.errorCode === 422) {
            passwordSection.open = true;
            pdfPassword.focus();
          }
          reject(new Error(snap.error || 'Conversion failed.'));
        }
      } catch (err) {
        es.close();
        activeStream = null;
        reject(err);
      }
    };

    es.onerror = () => {
      es.close();
      activeStream = null;
      reject(new Error('Lost progress stream connection to local server.'));
    };
  });
}

function uploadPdfForJob(formData) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', '/api/convert', true);

    xhr.upload.onprogress = (ev) => {
      if (!ev.lengthComputable) return;
      const pct = Math.min(10, Math.max(1, Math.round((ev.loaded / ev.total) * 10)));
      setProgress(pct, 'Uploading PDF to local engine...');
    };

    xhr.onload = () => {
      try {
        const parsed = JSON.parse(xhr.responseText || '{}');
        if (xhr.status >= 200 && xhr.status < 300 && parsed.jobId) {
          resolve(parsed.jobId);
          return;
        }
        reject(new Error(parsed.detail || `Upload failed (HTTP ${xhr.status}).`));
      } catch (_) {
        reject(new Error(`Upload failed (HTTP ${xhr.status}).`));
      }
    };

    xhr.onerror = () => reject(new Error('Network error communicating with local Python server.'));
    xhr.send(formData);
  });
}

dropZone.addEventListener('click', () => fileInput.click());
dropZone.addEventListener('keydown', (e) => {
  if (e.key === 'Enter' || e.key === ' ') {
    e.preventDefault();
    fileInput.click();
  }
});

['dragenter', 'dragover'].forEach((evt) => {
  dropZone.addEventListener(evt, (e) => {
    e.preventDefault();
    dropZone.classList.add('dragover');
  });
});

['dragleave', 'drop'].forEach((evt) => {
  dropZone.addEventListener(evt, (e) => {
    e.preventDefault();
    dropZone.classList.remove('dragover');
  });
});

dropZone.addEventListener('drop', (e) => {
  const file = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
  if (file) setSelectedFile(file);
});

fileInput.addEventListener('change', () => {
  if (fileInput.files && fileInput.files[0]) {
    setSelectedFile(fileInput.files[0]);
  }
});

resetBtn.addEventListener('click', resetUI);

convertForm.addEventListener('submit', async (e) => {
  e.preventDefault();
  if (!selectedFile) return;

  hideAlert();
  convertBtn.disabled = true;
  resetBtn.disabled = true;
  setProgress(2, 'Uploading PDF...');

  const formData = new FormData();
  formData.append('file', selectedFile);
  formData.append('mode', ocrMode.value || 'auto');
  if (pdfPassword.value) {
    formData.append('password', pdfPassword.value);
  }

  try {
    const jobId = await uploadPdfForJob(formData);
    setProgress(10, 'Initializing local OCR pipeline...');
    await trackJobProgress(jobId);
  } catch (err) {
    progressWrap.hidden = true;
    showAlert('error', err.message || 'Conversion failed.');
  } finally {
    convertBtn.disabled = false;
    resetBtn.disabled = false;
  }
});

loadHardwareBadge();
