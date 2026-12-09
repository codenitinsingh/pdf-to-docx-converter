# REST API Specification

Base URL (local default): `http://127.0.0.1:8000`

## `GET /health`
Returns server readiness and offline configuration metadata.

**Response (`200 OK`)**
```json
{
  "status": "ok",
  "service": "pdf-to-docx-converter",
  "offline": true,
  "version": "1.0.0",
  "maxUploadMb": 50
}
```

---

## `GET /`
Serves the single-page HTML5 converter UI (`src/public/index.html`). Static assets are mounted under `/static/`.

---

## `POST /convert`
Converts an uploaded PDF file into an editable `.docx` Word document completely offline, streams the file back, and removes temporary server files immediately afterward.

**Request (`multipart/form-data`)**
| Field | Type | Required | Description |
| :--- | :--- | :--- | :--- |
| `file` | binary (`.pdf`) | Yes | Source PDF file (default max size: 50 MB). |
| `password` | string | No | Optional password if the PDF is encrypted. |

**Example (`curl`)**
```bash
curl -X POST http://127.0.0.1:8000/convert \
  -F "file=@sample.pdf" \
  -o converted.docx
```

**Success Response (`200 OK`)**
- `Content-Type`: `application/vnd.openxmlformats-officedocument.wordprocessingml.document`
- `Content-Disposition`: `attachment; filename="<sanitized-name>.docx"`
- `X-Page-Count`: Number of pages converted
- `X-Output-Size`: Output `.docx` size in bytes

**Error Responses**
| HTTP Status | Condition | Sample JSON Body |
| :--- | :--- | :--- |
| `400 Bad Request` | Non-PDF file, missing `%PDF-` signature, empty or corrupted PDF | `{"detail": "Invalid file format: missing PDF header signature."}` |
| `413 Content Too Large` | Uploaded file exceeds `MAX_UPLOAD_MB` | `{"detail": "File exceeds the 50 MB upload limit."}` |
| `422 Unprocessable Entity` | Password-protected PDF missing or incorrect password | `{"detail": "This PDF is password-protected. Enter the PDF password and try again."}` |
| `500 Internal Server Error` | Unexpected conversion engine error | `{"detail": "Unexpected conversion error: ..."}` |
