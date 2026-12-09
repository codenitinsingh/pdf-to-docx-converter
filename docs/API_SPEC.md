# REST & SSE API Specification

Base URL (local default): `http://127.0.0.1:8000`

## `GET /health`
Returns server readiness, offline status, OCR engine info, and detected GPU/CPU hardware.

**Response (`200 OK`)**
```json
{
  "status": "ok",
  "service": "pdf-to-docx-converter",
  "offline": true,
  "version": "2.0.0",
  "maxUploadMb": 50,
  "ocrDpi": 300,
  "ocrEngine": "easyocr (hi+en)",
  "useGpu": true,
  "device": "cuda",
  "deviceLabel": "GPU (NVIDIA GeForce RTX 3050 Laptop GPU)",
  "cpuThreads": 16
}
```

---

## `GET /`
Serves the single-page HTML5 converter UI (`src/public/index.html`). Static assets are mounted under `/static/`.

---

## `POST /convert` (Synchronous Direct Download)
Converts an uploaded PDF file into an editable `.docx` Word document completely offline, streams the file back, and removes temporary server files immediately afterward.

**Request (`multipart/form-data`)**
| Field | Type | Required | Description |
| :--- | :--- | :--- | :--- |
| `file` | binary (`.pdf`) | Yes | Source PDF file (default max size: 50 MB). |
| `password` | string | No | Optional password if the PDF is encrypted. |
| `mode` | string | No | `"auto"` (default smart scan detection) or `"ocr"` (force 300 DPI OCR on all pages). |

**Success Response (`200 OK`)**
- `Content-Type`: `application/vnd.openxmlformats-officedocument.wordprocessingml.document`
- `Content-Disposition`: `attachment; filename="<sanitized-name>.docx"`
- `X-Page-Count`, `X-Output-Size`, `X-OCR-Pages`, `X-Device`

---

## Async Job Endpoints (Used by Web UI for Live Progress)
1. **`POST /api/convert`** (`file`, optional `password`, optional `mode`) -> `{"jobId": "<hex>"}`
2. **`GET /api/jobs/{jobId}`** -> JSON snapshot (`status`, `stage`, `message`, `percent`, `currentPage`, `totalPages`, `ocrPages`, `deviceLabel`).
3. **`GET /api/jobs/{jobId}/progress`** -> Server-Sent Events (`text/event-stream`) pushing live stage updates (`"Rendering Page 1/5 at 300 DPI..."`, `"Preprocessing Page 1/5..."`, `"Extracting Hindi/English Text via GPU..."`, `"Building Editable DOCX..."`).
4. **`GET /api/jobs/{jobId}/download`** -> Streams the editable `.docx` and deletes the temporary job folder immediately via `BackgroundTasks`.

**Error Responses**
| HTTP Status | Condition |
| :--- | :--- |
| `400 Bad Request` | Non-PDF file, missing `%PDF-` signature, empty or corrupted PDF |
| `413 Content Too Large` | Uploaded file exceeds `MAX_UPLOAD_MB` |
| `422 Unprocessable Entity` | Password-protected PDF missing or incorrect password |
| `500 Internal Server Error` | Unexpected conversion engine error |
