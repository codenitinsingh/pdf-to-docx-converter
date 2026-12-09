const dropZone = document.getElementById('dropZone');
const fileInput = document.getElementById('fileInput');
const fileMeta = document.getElementById('fileMeta');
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
  selectedFile = null;
  fileInput.value = '';
  pdfPassword.value = '';
  fileMeta.textContent = 'Supports standard & password-unlocked PDFs (up to 50 MB)';
  convertBtn.disabled = true;
  resetBtn.hidden = true;
  progressWrap.hidden = true;
  progressBar.classList.remove('indeterminate');
  progressBar.style.width = '0%';
  hideAlert();
}

function extractFilename(disposition, fallbackName) {
  if (disposition) {
    const match = disposition.match(/filename\*?=(?:UTF-8'')?"?([^";]+)"?/i);
    if (match && match[1]) return decodeURIComponent(match[1]);
  }
  return fallbackName.replace(/\.pdf$/i, '') + '.docx';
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

convertForm.addEventListener('submit', (e) => {
  e.preventDefault();
  if (!selectedFile) return;

  hideAlert();
  convertBtn.disabled = true;
  resetBtn.disabled = true;
  progressWrap.hidden = false;
  progressBar.classList.remove('indeterminate');
  progressBar.style.width = '0%';
  progressLabel.textContent = 'Uploading PDF...';
  progressPct.textContent = '0%';

  const formData = new FormData();
  formData.append('file', selectedFile);
  if (pdfPassword.value) {
    formData.append('password', pdfPassword.value);
  }

  const xhr = new XMLHttpRequest();
  xhr.open('POST', '/convert', true);
  xhr.responseType = 'blob';

  xhr.upload.onprogress = (ev) => {
    if (!ev.lengthComputable) return;
    const pct = Math.min(100, Math.round((ev.loaded / ev.total) * 100));
    progressBar.style.width = `${pct}%`;
    progressPct.textContent = `${pct}%`;
    if (pct === 100) {
      progressLabel.textContent = 'Analyzing layout & generating DOCX...';
      progressBar.classList.add('indeterminate');
    }
  };

  xhr.onload = async () => {
    progressBar.classList.remove('indeterminate');
    convertBtn.disabled = false;
    resetBtn.disabled = false;

    if (xhr.status >= 200 && xhr.status < 300) {
      const blob = xhr.response;
      const outName = extractFilename(
        xhr.getResponseHeader('Content-Disposition'),
        selectedFile.name
      );
      const pages = xhr.getResponseHeader('X-Page-Count') || '?';
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = outName;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);

      progressLabel.textContent = 'Completed';
      progressPct.textContent = '100%';
      progressBar.style.width = '100%';
      showAlert(
        'success',
        `Downloaded ${outName} (${pages} page(s), ${formatBytes(blob.size)}). Temporary server files were automatically deleted.`
      );
      return;
    }

    progressWrap.hidden = true;
    let detail = `Conversion failed (HTTP ${xhr.status}).`;
    try {
      const text = await xhr.response.text();
      const parsed = JSON.parse(text);
      if (parsed && parsed.detail) detail = parsed.detail;
    } catch (_) {
      // keep fallback detail
    }
    if (xhr.status === 422) {
      passwordSection.open = true;
      pdfPassword.focus();
    }
    showAlert('error', detail);
  };

  xhr.onerror = () => {
    progressBar.classList.remove('indeterminate');
    progressWrap.hidden = true;
    convertBtn.disabled = false;
    resetBtn.disabled = false;
    showAlert('error', 'Network error communicating with local Python server.');
  };

  xhr.send(formData);
});
