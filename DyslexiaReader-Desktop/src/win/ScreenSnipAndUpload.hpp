#pragma once
#include <windows.h>
#include <gdiplus.h>
#include <winhttp.h>
#include <objidl.h>
#include <string>
#include <vector>
#include <thread>
#include <atomic>
#include "json.hpp"

#pragma comment(lib, "gdiplus.lib")
#pragma comment(lib, "winhttp.lib")

// Custom message posted from background WinHTTP worker thread to the UI window
#define WM_EXTRACTION_COMPLETE (WM_USER + 20)

namespace ScreenSnipAndUpload {

    struct ExtractionResult {
        bool success = false;
        bool appendMode = false;
        std::wstring extractedText;
        std::wstring statusMessage;
    };

    struct BackendConfig {
        std::wstring host = L"localhost";
        INTERNET_PORT port = 8000;
        std::wstring endpointPath = L"/api/v1/documents/extract";
        bool useHttps = false;
        std::wstring bearerToken; // Populated in Block 3 (PKCE + DPAPI)
    };

    inline BackendConfig g_backendConfig;
    inline std::atomic<bool> g_appendNextSnip{ false };

    // Internal state for the full-screen snipping overlay
    struct SnipOverlayState {
        HWND hwndTargetNotify = nullptr;
        bool isHandwriting = false;
        bool isDragging = false;
        POINT ptStart = { 0, 0 };
        POINT ptCurrent = { 0, 0 };
        HBITMAP hScreenBitmap = nullptr;
        int virtualX = 0;
        int virtualY = 0;
        int virtualWidth = 0;
        int virtualHeight = 0;
    };

    inline SnipOverlayState g_snipState;

    // Helper: Convert UTF-16 wstring to UTF-8 string
    inline std::string WideToUtf8(const std::wstring& wide) {
        if (wide.empty()) return "";
        int len = WideCharToMultiByte(CP_UTF8, 0, wide.data(), static_cast<int>(wide.size()), nullptr, 0, nullptr, nullptr);
        if (len <= 0) return "";
        std::string utf8(len, '\0');
        WideCharToMultiByte(CP_UTF8, 0, wide.data(), static_cast<int>(wide.size()), &utf8[0], len, nullptr, nullptr);
        return utf8;
    }

    // Helper: Convert UTF-8 string to UTF-16 wstring
    inline std::wstring Utf8ToWide(const std::string& utf8) {
        if (utf8.empty()) return L"";
        int len = MultiByteToWideChar(CP_UTF8, 0, utf8.data(), static_cast<int>(utf8.size()), nullptr, 0);
        if (len <= 0) return L"";
        std::wstring wide(len, L'\0');
        MultiByteToWideChar(CP_UTF8, 0, utf8.data(), static_cast<int>(utf8.size()), &wide[0], len);
        return wide;
    }

    // Helper: Locate GDI+ PNG encoder CLSID
    inline bool GetPngEncoderClsid(CLSID* pClsid) {
        UINT num = 0;
        UINT size = 0;
        Gdiplus::GetImageEncodersSize(&num, &size);
        if (size == 0) return false;

        std::vector<BYTE> buffer(size);
        auto* pImageCodecInfo = reinterpret_cast<Gdiplus::ImageCodecInfo*>(buffer.data());
        Gdiplus::GetImageEncoders(num, size, pImageCodecInfo);

        for (UINT j = 0; j < num; ++j) {
            if (wcscmp(pImageCodecInfo[j].MimeType, L"image/png") == 0) {
                *pClsid = pImageCodecInfo[j].Clsid;
                return true;
            }
        }
        return false;
    }

    // Encode a cropped HBITMAP into an in-memory PNG byte buffer
    inline bool EncodeBitmapToPngBytes(HBITMAP hBitmap, std::vector<BYTE>& outPngBytes) {
        Gdiplus::GdiplusStartupInput gdiplusStartupInput;
        ULONG_PTR gdiplusToken = 0;
        if (Gdiplus::GdiplusStartup(&gdiplusToken, &gdiplusStartupInput, nullptr) != Gdiplus::Ok) {
            return false;
        }

        bool encoded = false;
        {
            Gdiplus::Bitmap bmp(hBitmap, nullptr);
            CLSID pngClsid;
            if (bmp.GetLastStatus() == Gdiplus::Ok && GetPngEncoderClsid(&pngClsid)) {
                IStream* pStream = nullptr;
                if (SUCCEEDED(CreateStreamOnHGlobal(nullptr, TRUE, &pStream)) && pStream) {
                    if (bmp.Save(pStream, &pngClsid, nullptr) == Gdiplus::Ok) {
                        STATSTG stat = {};
                        if (SUCCEEDED(pStream->Stat(&stat, STATFLAG_NONAME)) && stat.cbSize.QuadPart > 0) {
                            ULONG byteSize = static_cast<ULONG>(stat.cbSize.QuadPart);
                            outPngBytes.resize(byteSize);
                            LARGE_INTEGER zero = {};
                            pStream->Seek(zero, STREAM_SEEK_SET, nullptr);
                            ULONG bytesRead = 0;
                            if (SUCCEEDED(pStream->Read(outPngBytes.data(), byteSize, &bytesRead)) && bytesRead == byteSize) {
                                encoded = true;
                            }
                        }
                    }
                    pStream->Release();
                }
            }
        }

        Gdiplus::GdiplusShutdown(gdiplusToken);
        return encoded;
    }

    // Asynchronous WinHTTP multipart/form-data upload worker
    inline void UploadBufferAsync(
        HWND hwndNotify,
        std::vector<BYTE> fileBytes,
        std::string fileNameUtf8,
        std::string mimeTypeUtf8,
        bool isHandwriting,
        bool appendMode) {

        std::thread([hwndNotify,
            data = std::move(fileBytes),
            fileName = std::move(fileNameUtf8),
            mimeType = std::move(mimeTypeUtf8),
            isHandwriting,
            appendMode]() {

                auto* result = new ExtractionResult();
                result->appendMode = appendMode;

                if (data.empty()) {
                    result->success = false;
                    result->statusMessage = L"Upload aborted: empty image or file buffer.";
                    PostMessageW(hwndNotify, WM_EXTRACTION_COMPLETE, 0, reinterpret_cast<LPARAM>(result));
                    return;
                }

                const std::string boundary = "----DyslexiaReaderBoundary987654321";
                std::string bodyPrefix;
                bodyPrefix += "--" + boundary + "\r\n";
                bodyPrefix += "Content-Disposition: form-data; name=\"mode\"\r\n\r\n";
                bodyPrefix += (isHandwriting ? "handwriting" : "standard");
                bodyPrefix += "\r\n";

                bodyPrefix += "--" + boundary + "\r\n";
                bodyPrefix += "Content-Disposition: form-data; name=\"file\"; filename=\"" + fileName + "\"\r\n";
                bodyPrefix += "Content-Type: " + mimeType + "\r\n\r\n";

                std::string bodySuffix = "\r\n--" + boundary + "--\r\n";

                std::vector<BYTE> payload;
                payload.reserve(bodyPrefix.size() + data.size() + bodySuffix.size());
                payload.insert(payload.end(), bodyPrefix.begin(), bodyPrefix.end());
                payload.insert(payload.end(), data.begin(), data.end());
                payload.insert(payload.end(), bodySuffix.begin(), bodySuffix.end());

                HINTERNET hSession = WinHttpOpen(
                    L"DyslexiaReader-Desktop/1.0",
                    WINHTTP_ACCESS_TYPE_DEFAULT_PROXY,
                    WINHTTP_NO_PROXY_NAME,
                    WINHTTP_NO_PROXY_BYPASS,
                    0);

                if (!hSession) {
                    result->success = false;
                    result->statusMessage = L"WinHTTP initialization failed.";
                    PostMessageW(hwndNotify, WM_EXTRACTION_COMPLETE, 0, reinterpret_cast<LPARAM>(result));
                    return;
                }

                // Reasonable timeouts (connect 5s, send 15s, receive 30s for OCR/handwriting)
                WinHttpSetTimeouts(hSession, 5000, 5000, 15000, 30000);

                HINTERNET hConnect = WinHttpConnect(
                    hSession,
                    g_backendConfig.host.c_str(),
                    g_backendConfig.port,
                    0);

                if (!hConnect) {
                    WinHttpCloseHandle(hSession);
                    result->success = false;
                    result->statusMessage = L"Failed to connect to extraction backend.";
                    PostMessageW(hwndNotify, WM_EXTRACTION_COMPLETE, 0, reinterpret_cast<LPARAM>(result));
                    return;
                }

                DWORD flags = g_backendConfig.useHttps ? WINHTTP_FLAG_SECURE : 0;
                HINTERNET hRequest = WinHttpOpenRequest(
                    hConnect,
                    L"POST",
                    g_backendConfig.endpointPath.c_str(),
                    nullptr,
                    WINHTTP_NO_REFERER,
                    WINHTTP_DEFAULT_ACCEPT_TYPES,
                    flags);

                if (!hRequest) {
                    WinHttpCloseHandle(hConnect);
                    WinHttpCloseHandle(hSession);
                    result->success = false;
                    result->statusMessage = L"Failed to create HTTP POST request.";
                    PostMessageW(hwndNotify, WM_EXTRACTION_COMPLETE, 0, reinterpret_cast<LPARAM>(result));
                    return;
                }

                std::wstring contentTypeHeader = L"Content-Type: multipart/form-data; boundary=" + Utf8ToWide(boundary) + L"\r\n";
                WinHttpAddRequestHeaders(hRequest, contentTypeHeader.c_str(), static_cast<DWORD>(-1L), WINHTTP_ADDREQ_FLAG_ADD | WINHTTP_ADDREQ_FLAG_REPLACE);

                if (!g_backendConfig.bearerToken.empty()) {
                    std::wstring authHeader = L"Authorization: Bearer " + g_backendConfig.bearerToken + L"\r\n";
                    WinHttpAddRequestHeaders(hRequest, authHeader.c_str(), static_cast<DWORD>(-1L), WINHTTP_ADDREQ_FLAG_ADD | WINHTTP_ADDREQ_FLAG_REPLACE);
                }

                BOOL sent = WinHttpSendRequest(
                    hRequest,
                    WINHTTP_NO_ADDITIONAL_HEADERS,
                    0,
                    payload.data(),
                    static_cast<DWORD>(payload.size()),
                    static_cast<DWORD>(payload.size()),
                    0);

                if (sent && WinHttpReceiveResponse(hRequest, nullptr)) {
                    DWORD statusCode = 0;
                    DWORD statusSize = sizeof(statusCode);
                    WinHttpQueryHeaders(
                        hRequest,
                        WINHTTP_QUERY_STATUS_CODE | WINHTTP_QUERY_FLAG_NUMBER,
                        WINHTTP_HEADER_NAME_BY_INDEX,
                        &statusCode,
                        &statusSize,
                        WINHTTP_NO_HEADER_INDEX);

                    std::string responseBody;
                    DWORD bytesAvailable = 0;
                    while (WinHttpQueryDataAvailable(hRequest, &bytesAvailable) && bytesAvailable > 0) {
                        std::vector<char> chunk(bytesAvailable);
                        DWORD bytesRead = 0;
                        if (WinHttpReadData(hRequest, chunk.data(), bytesAvailable, &bytesRead) && bytesRead > 0) {
                            responseBody.append(chunk.data(), bytesRead);
                        }
                    }

                    if (statusCode >= 200 && statusCode < 300) {
                        try {
                            auto parsed = nlohmann::json::parse(responseBody);
                            std::string extractedUtf8;
                            if (parsed.contains("text") && parsed["text"].is_string()) {
                                extractedUtf8 = parsed["text"].get<std::string>();
                            }
                            else if (parsed.contains("content") && parsed["content"].is_string()) {
                                extractedUtf8 = parsed["content"].get<std::string>();
                            }
                            else {
                                extractedUtf8 = responseBody;
                            }

                            result->success = true;
                            result->extractedText = Utf8ToWide(extractedUtf8);
                            result->statusMessage = isHandwriting
                                ? L"Handwriting snip extracted"
                                : L"Document/snip extracted";
                        }
                        catch (...) {
                            result->success = false;
                            result->statusMessage = L"Invalid JSON response from extraction service.";
                        }
                    }
                    else {
                        result->success = false;
                        result->statusMessage = L"Backend returned HTTP status " + std::to_wstring(statusCode);
                    }
                }
                else {
                    result->success = false;
                    result->statusMessage = L"Network error while uploading to extraction service.";
                }

                WinHttpCloseHandle(hRequest);
                WinHttpCloseHandle(hConnect);
                WinHttpCloseHandle(hSession);

                PostMessageW(hwndNotify, WM_EXTRACTION_COMPLETE, 0, reinterpret_cast<LPARAM>(result));
            }).detach();
    }

    // Read a local file (.pdf, .docx, .png, .jpg, .webp) and upload asynchronously via WinHTTP
    inline void UploadLocalFileAsync(HWND hwndNotify, const std::wstring& filePath, bool appendMode) {
        std::ifstream file(filePath, std::ios::binary);
        if (!file.is_open()) {
            auto* err = new ExtractionResult();
            err->success = false;
            err->statusMessage = L"Unable to open selected file for upload.";
            PostMessageW(hwndNotify, WM_EXTRACTION_COMPLETE, 0, reinterpret_cast<LPARAM>(err));
            return;
        }

        std::vector<BYTE> bytes((std::istreambuf_iterator<char>(file)), std::istreambuf_iterator<char>());
        size_t slashPos = filePath.find_last_of(L"\\/");
        std::wstring fileNameW = (slashPos == std::wstring::npos) ? filePath : filePath.substr(slashPos + 1);

        UploadBufferAsync(
            hwndNotify,
            std::move(bytes),
            WideToUtf8(fileNameW),
            "application/octet-stream",
            false,
            appendMode);
    }

    // Crop selected rectangle from captured virtual desktop bitmap and dispatch async upload
    inline void FinalizeSnipSelection(const RECT& selRect) {
        int width = selRect.right - selRect.left;
        int height = selRect.bottom - selRect.top;
        if (width < 8 || height < 8 || !g_snipState.hScreenBitmap) {
            return;
        }

        HDC hdcScreen = GetDC(nullptr);
        HDC hdcSrc = CreateCompatibleDC(hdcScreen);
        HDC hdcDst = CreateCompatibleDC(hdcScreen);

        HBITMAP hOldSrc = static_cast<HBITMAP>(SelectObject(hdcSrc, g_snipState.hScreenBitmap));
        HBITMAP hCropped = CreateCompatibleBitmap(hdcScreen, width, height);
        HBITMAP hOldDst = static_cast<HBITMAP>(SelectObject(hdcDst, hCropped));

        BitBlt(hdcDst, 0, 0, width, height, hdcSrc, selRect.left, selRect.top, SRCCOPY);

        SelectObject(hdcSrc, hOldSrc);
        SelectObject(hdcDst, hOldDst);
        DeleteDC(hdcSrc);
        DeleteDC(hdcDst);
        ReleaseDC(nullptr, hdcScreen);

        std::vector<BYTE> pngBytes;
        bool encoded = EncodeBitmapToPngBytes(hCropped, pngBytes);
        DeleteObject(hCropped);

        if (encoded) {
            bool append = g_appendNextSnip.load();
            UploadBufferAsync(
                g_snipState.hwndTargetNotify,
                std::move(pngBytes),
                g_snipState.isHandwriting ? "handwriting_snip.png" : "screen_snip.png",
                "image/png",
                g_snipState.isHandwriting,
                append);
        }
    }

    // Window procedure for the full-screen snipping overlay
    inline LRESULT CALLBACK SnipOverlayProc(HWND hwnd, UINT uMsg, WPARAM wParam, LPARAM lParam) {
        switch (uMsg) {
        case WM_KEYDOWN: {
            if (wParam == VK_ESCAPE) {
                DestroyWindow(hwnd);
            }
            return 0;
        }

        case WM_LBUTTONDOWN: {
            g_snipState.isDragging = true;
            g_snipState.ptStart.x = LOWORD(lParam);
            g_snipState.ptStart.y = HIWORD(lParam);
            g_snipState.ptCurrent = g_snipState.ptStart;
            SetCapture(hwnd);
            InvalidateRect(hwnd, nullptr, FALSE);
            return 0;
        }

        case WM_MOUSEMOVE: {
            if (g_snipState.isDragging) {
                g_snipState.ptCurrent.x = static_cast<short>(LOWORD(lParam));
                g_snipState.ptCurrent.y = static_cast<short>(HIWORD(lParam));
                InvalidateRect(hwnd, nullptr, FALSE);
            }
            return 0;
        }

        case WM_LBUTTONUP: {
            if (g_snipState.isDragging) {
                g_snipState.isDragging = false;
                ReleaseCapture();

                RECT selRect = {
                    (std::min)(g_snipState.ptStart.x, g_snipState.ptCurrent.x),
                    (std::min)(g_snipState.ptStart.y, g_snipState.ptCurrent.y),
                    (std::max)(g_snipState.ptStart.x, g_snipState.ptCurrent.x),
                    (std::max)(g_snipState.ptStart.y, g_snipState.ptCurrent.y)
                };

                ShowWindow(hwnd, SW_HIDE);
                FinalizeSnipSelection(selRect);
                DestroyWindow(hwnd);
            }
            return 0;
        }

        case WM_PAINT: {
            PAINTSTRUCT ps;
            HDC hdc = BeginPaint(hwnd, &ps);

            // Double-buffer rendering to eliminate flicker during drag
            HDC hdcMem = CreateCompatibleDC(hdc);
            HBITMAP hBackBuffer = CreateCompatibleBitmap(hdc, g_snipState.virtualWidth, g_snipState.virtualHeight);
            HBITMAP hOldBack = static_cast<HBITMAP>(SelectObject(hdcMem, hBackBuffer));

            HDC hdcSnap = CreateCompatibleDC(hdc);
            HBITMAP hOldSnap = static_cast<HBITMAP>(SelectObject(hdcSnap, g_snipState.hScreenBitmap));
            BitBlt(hdcMem, 0, 0, g_snipState.virtualWidth, g_snipState.virtualHeight, hdcSnap, 0, 0, SRCCOPY);
            SelectObject(hdcSnap, hOldSnap);
            DeleteDC(hdcSnap);

            // Draw selection rectangle and instruction banner
            if (g_snipState.isDragging) {
                RECT sel = {
                    (std::min)(g_snipState.ptStart.x, g_snipState.ptCurrent.x),
                    (std::min)(g_snipState.ptStart.y, g_snipState.ptCurrent.y),
                    (std::max)(g_snipState.ptStart.x, g_snipState.ptCurrent.x),
                    (std::max)(g_snipState.ptStart.y, g_snipState.ptCurrent.y)
                };

                HPEN hPen = CreatePen(PS_SOLID, 2, g_snipState.isHandwriting ? RGB(255, 140, 0) : RGB(0, 120, 215));
                HGDIOBJ hOldPen = SelectObject(hdcMem, hPen);
                HGDIOBJ hOldBrush = SelectObject(hdcMem, GetStockObject(NULL_BRUSH));
                Rectangle(hdcMem, sel.left, sel.top, sel.right, sel.bottom);
                SelectObject(hdcMem, hOldBrush);
                SelectObject(hdcMem, hOldPen);
                DeleteObject(hPen);
            }

            // Top-left mode hint banner
            RECT banner = { 24, 24, 560, 62 };
            HBRUSH hBannerBrush = CreateSolidBrush(RGB(25, 25, 28));
            FillRect(hdcMem, &banner, hBannerBrush);
            DeleteObject(hBannerBrush);

            SetBkMode(hdcMem, TRANSPARENT);
            SetTextColor(hdcMem, RGB(255, 255, 255));
            std::wstring hint = g_snipState.isHandwriting
                ? L"Handwriting Snip (Ctrl+Shift+H): Drag to select area, ESC to cancel"
                : L"Screen Snip: Drag to select area, ESC to cancel";
            if (g_appendNextSnip.load()) {
                hint += L" [Append Mode ON]";
            }
            InflateRect(&banner, -12, -8);
            DrawTextW(hdcMem, hint.c_str(), -1, &banner, DT_LEFT | DT_VCENTER | DT_SINGLELINE);

            BitBlt(hdc, 0, 0, g_snipState.virtualWidth, g_snipState.virtualHeight, hdcMem, 0, 0, SRCCOPY);
            SelectObject(hdcMem, hOldBack);
            DeleteObject(hBackBuffer);
            DeleteDC(hdcMem);

            EndPaint(hwnd, &ps);
            return 0;
        }

        case WM_DESTROY: {
            if (g_snipState.hScreenBitmap) {
                DeleteObject(g_snipState.hScreenBitmap);
                g_snipState.hScreenBitmap = nullptr;
            }
            return 0;
        }
        }
        return DefWindowProcW(hwnd, uMsg, wParam, lParam);
    }

    // Launch full-screen region capture across all monitors
    inline void StartScreenSnip(HINSTANCE hInstance, HWND hwndNotify, bool isHandwriting) {
        if (g_snipState.hScreenBitmap) {
            DeleteObject(g_snipState.hScreenBitmap);
            g_snipState.hScreenBitmap = nullptr;
        }

        g_snipState.hwndTargetNotify = hwndNotify;
        g_snipState.isHandwriting = isHandwriting;
        g_snipState.isDragging = false;
        g_snipState.virtualX = GetSystemMetrics(SM_XVIRTUALSCREEN);
        g_snipState.virtualY = GetSystemMetrics(SM_YVIRTUALSCREEN);
        g_snipState.virtualWidth = GetSystemMetrics(SM_CXVIRTUALSCREEN);
        g_snipState.virtualHeight = GetSystemMetrics(SM_CYVIRTUALSCREEN);

        HDC hdcScreen = GetDC(nullptr);
        HDC hdcMem = CreateCompatibleDC(hdcScreen);
        g_snipState.hScreenBitmap = CreateCompatibleBitmap(hdcScreen, g_snipState.virtualWidth, g_snipState.virtualHeight);
        HBITMAP hOld = static_cast<HBITMAP>(SelectObject(hdcMem, g_snipState.hScreenBitmap));
        BitBlt(hdcMem, 0, 0, g_snipState.virtualWidth, g_snipState.virtualHeight, hdcScreen, g_snipState.virtualX, g_snipState.virtualY, SRCCOPY);
        SelectObject(hdcMem, hOld);
        DeleteDC(hdcMem);
        ReleaseDC(nullptr, hdcScreen);

        const wchar_t* className = L"DyslexiaReaderSnipOverlay";
        WNDCLASSW wc = {};
        wc.lpfnWndProc = SnipOverlayProc;
        wc.hInstance = hInstance;
        wc.hCursor = LoadCursor(nullptr, IDC_CROSS);
        wc.lpszClassName = className;
        RegisterClassW(&wc);

        HWND hwndOverlay = CreateWindowExW(
            WS_EX_TOPMOST | WS_EX_TOOLWINDOW,
            className,
            L"Screen Snip",
            WS_POPUP,
            g_snipState.virtualX,
            g_snipState.virtualY,
            g_snipState.virtualWidth,
            g_snipState.virtualHeight,
            nullptr,
            nullptr,
            hInstance,
            nullptr);

        ShowWindow(hwndOverlay, SW_SHOW);
        SetForegroundWindow(hwndOverlay);
    }

} // namespace ScreenSnipAndUpload