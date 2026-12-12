#include "AuthAndProfileSync.hpp"   // Must be included first (loads winsock2.h before windows.h)
#include <windows.h>
#include <roapi.h>                  // For RoInitialize
#include <shellapi.h>               // For System Tray
#include <shlobj.h>                 // For %LOCALAPPDATA%
#include <string>
#include <fstream>
#include "json.hpp"                 // External JSON library
#include "FileImport.hpp"           // Local file import module (Ctrl+O and Drag-and-Drop)
#include "ScreenSnipAndUpload.hpp"  // Screen snip, Append Next Snip, and async WinHTTP upload

// Application identifiers
#define ID_TRAY_ICON 1001
#define WM_TRAYICON (WM_USER + 1)
#define IDM_CAPTURE 2001
#define IDM_CLIPBOARD 2002
#define IDM_TOGGLE_MODE 2003
#define IDM_EXIT 2004
#define IDM_OPEN_FILE 2005
#define IDM_CAPTURE_HANDWRITING 2006
#define IDM_APPEND_SNIP 2007
#define IDM_SIGN_IN 2008
#define IDM_SIGN_OUT 2009
#define IDM_SYNC_PROFILE 2010

#define HOTKEY_CAPTURE 1
#define HOTKEY_CLIPBOARD 2
#define HOTKEY_HANDWRITING 3
#define HOTKEY_APPEND_TOGGLE 4

HINSTANCE g_hInstance = NULL;
HWND hwndFloating = NULL;
HWND hwndFocus = NULL;
bool isFocusMode = false;
bool g_hasUserContent = false;
bool g_isSignedIn = false;
std::wstring g_loadedText = L"Drag and drop a file (.txt, .pdf, .docx, image) here, press Ctrl+O to open, or Ctrl+Shift+H for handwriting snip.";

void UpdateReaderTitle(const std::wstring& status) {
    if (!hwndFloating) return;
    std::wstring title = L"Floating Reader - " + status;
    if (ScreenSnipAndUpload::g_appendNextSnip.load()) {
        title += L" [Append: ON]";
    }
    if (g_isSignedIn) {
        title += L" [Signed In]";
    }
    SetWindowTextW(hwndFloating, title.c_str());
}

void ApplyExtractedOrLoadedText(const std::wstring& newText, bool append) {
    if (append && g_hasUserContent && !g_loadedText.empty()) {
        g_loadedText += L"\r\n\r\n" + newText;
    }
    else {
        g_loadedText = newText;
    }
    g_hasUserContent = true;

    if (hwndFloating) {
        ShowWindow(hwndFloating, SW_SHOW);
        InvalidateRect(hwndFloating, NULL, TRUE);
    }
    if (hwndFocus && isFocusMode) {
        InvalidateRect(hwndFocus, NULL, TRUE);
    }
}

// Global callbacks for local and remote file import
FileImport::ImportCallbacks g_importCallbacks = {
    // 1. Immediate offline loading for .txt files
    [](const std::wstring& text, const std::wstring& /*path*/) {
        ApplyExtractedOrLoadedText(text, ScreenSnipAndUpload::g_appendNextSnip.load());
    },
    // 2. Async WinHTTP upload for .pdf, .docx, .png, .jpg, .webp
    [](const std::wstring& path) {
        UpdateReaderTitle(L"Uploading document to extraction service...");
        ScreenSnipAndUpload::UploadLocalFileAsync(
            hwndFloating,
            path,
            ScreenSnipAndUpload::g_appendNextSnip.load());
    },
    // 3. Status feedback in the window title bar
    [](const std::wstring& msg) {
        UpdateReaderTitle(msg);
    }
};

// Initialize persisted session and profile cache on startup
void InitializeSessionAndProfile() {
    AuthAndProfileSync::ReadingProfile cachedProfile;
    AuthAndProfileSync::LoadLocalProfileCache(cachedProfile);
    {
        std::lock_guard<std::mutex> lock(AuthAndProfileSync::g_stateMutex);
        AuthAndProfileSync::g_currentProfile = cachedProfile;
    }
    AuthAndProfileSync::SaveLocalProfileCache(cachedProfile);

    AuthAndProfileSync::TokenSet storedTokens;
    if (AuthAndProfileSync::LoadTokensSecurely(storedTokens)) {
        {
            std::lock_guard<std::mutex> lock(AuthAndProfileSync::g_stateMutex);
            AuthAndProfileSync::g_tokens = storedTokens;
        }
        ScreenSnipAndUpload::g_backendConfig.bearerToken = AuthAndProfileSync::Utf8ToWide(storedTokens.accessToken);
        g_isSignedIn = true;
    }
}

// Main window procedure
LRESULT CALLBACK WindowProc(HWND hwnd, UINT uMsg, WPARAM wParam, LPARAM lParam) {
    switch (uMsg) {
    case WM_CREATE: {
        DragAcceptFiles(hwnd, TRUE);
        return 0;
    }

    case WM_DROPFILES: {
        FileImport::HandleDropFiles(reinterpret_cast<HDROP>(wParam), g_importCallbacks);
        return 0;
    }

    case WM_EXTRACTION_COMPLETE: {
        auto* res = reinterpret_cast<ScreenSnipAndUpload::ExtractionResult*>(lParam);
        if (res) {
            if (res->success) {
                ApplyExtractedOrLoadedText(res->extractedText, res->appendMode);
                UpdateReaderTitle(res->statusMessage);
            }
            else {
                UpdateReaderTitle(res->statusMessage);
            }
            delete res;
        }
        return 0;
    }

    case WM_AUTH_COMPLETE: {
        auto* authRes = reinterpret_cast<AuthAndProfileSync::AuthResult*>(lParam);
        if (authRes) {
            if (authRes->success) {
                g_isSignedIn = true;
                ScreenSnipAndUpload::g_backendConfig.bearerToken = authRes->accessToken;
                UpdateReaderTitle(authRes->statusMessage);
                // Pull latest reading profile immediately after sign-in
                AuthAndProfileSync::PullProfileAsync(hwndFloating);
            }
            else {
                UpdateReaderTitle(authRes->statusMessage);
            }
            delete authRes;
        }
        return 0;
    }

    case WM_PROFILE_SYNCED: {
        auto* syncRes = reinterpret_cast<AuthAndProfileSync::ProfileSyncResult*>(lParam);
        if (syncRes) {
            UpdateReaderTitle(syncRes->statusMessage);
            if (syncRes->success && hwndFloating) {
                InvalidateRect(hwndFloating, NULL, TRUE);
            }
            delete syncRes;
        }
        return 0;
    }

    case WM_PAINT: {
        PAINTSTRUCT ps;
        HDC hdc = BeginPaint(hwnd, &ps);
        RECT rc;
        GetClientRect(hwnd, &rc);
        InflateRect(&rc, -16, -16);
        SetBkMode(hdc, TRANSPARENT);
        DrawTextW(hdc, g_loadedText.c_str(), -1, &rc, DT_LEFT | DT_TOP | DT_WORDBREAK);
        EndPaint(hwnd, &ps);
        return 0;
    }

    case WM_HOTKEY: {
        if (wParam == HOTKEY_CAPTURE) {
            UpdateReaderTitle(L"Select screen region...");
            ScreenSnipAndUpload::StartScreenSnip(g_hInstance, hwndFloating, false);
        }
        else if (wParam == HOTKEY_HANDWRITING) {
            UpdateReaderTitle(L"Select handwriting region...");
            ScreenSnipAndUpload::StartScreenSnip(g_hInstance, hwndFloating, true);
        }
        else if (wParam == HOTKEY_APPEND_TOGGLE) {
            bool nextState = !ScreenSnipAndUpload::g_appendNextSnip.load();
            ScreenSnipAndUpload::g_appendNextSnip.store(nextState);
            UpdateReaderTitle(nextState ? L"Append Next Snip enabled" : L"Append Next Snip disabled");
        }
        else if (wParam == HOTKEY_CLIPBOARD) {
            if (OpenClipboard(nullptr)) {
                HANDLE hData = GetClipboardData(13); // 13 = CF_UNICODETEXT
                if (hData != nullptr) {
                    wchar_t* text = static_cast<wchar_t*>(GlobalLock(hData));
                    if (text) {
                        ApplyExtractedOrLoadedText(text, ScreenSnipAndUpload::g_appendNextSnip.load());
                        UpdateReaderTitle(L"Loaded text from clipboard");
                    }
                    GlobalUnlock(hData);
                }
                CloseClipboard();
            }
        }
        return 0;
    }

    case WM_TRAYICON: {
        if (lParam == WM_RBUTTONUP) {
            POINT pt;
            GetCursorPos(&pt);
            HMENU hMenu = CreatePopupMenu();
            InsertMenuW(hMenu, -1, MF_BYPOSITION | MF_STRING, IDM_OPEN_FILE, L"Open File... (Ctrl+O)");
            InsertMenuW(hMenu, -1, MF_BYPOSITION | MF_STRING, IDM_CAPTURE, L"Capture Screen (Ctrl+Shift+Space)");
            InsertMenuW(hMenu, -1, MF_BYPOSITION | MF_STRING, IDM_CAPTURE_HANDWRITING, L"Handwriting Snip (Ctrl+Shift+H)");

            UINT appendFlags = MF_BYPOSITION | MF_STRING | (ScreenSnipAndUpload::g_appendNextSnip.load() ? MF_CHECKED : MF_UNCHECKED);
            InsertMenuW(hMenu, -1, appendFlags, IDM_APPEND_SNIP, L"Append Next Snip (Ctrl+Shift+A)");

            InsertMenuW(hMenu, -1, MF_BYPOSITION | MF_SEPARATOR, 0, NULL);
            InsertMenuW(hMenu, -1, MF_BYPOSITION | MF_STRING, IDM_CLIPBOARD, L"Read Clipboard (Ctrl+Shift+V)");
            InsertMenuW(hMenu, -1, MF_BYPOSITION | MF_STRING, IDM_TOGGLE_MODE, L"Switch Mode");

            InsertMenuW(hMenu, -1, MF_BYPOSITION | MF_SEPARATOR, 0, NULL);
            if (!g_isSignedIn) {
                InsertMenuW(hMenu, -1, MF_BYPOSITION | MF_STRING, IDM_SIGN_IN, L"Sign In (OAuth PKCE)");
            }
            else {
                InsertMenuW(hMenu, -1, MF_BYPOSITION | MF_STRING, IDM_SYNC_PROFILE, L"Sync Profile Now (ETag)");
                InsertMenuW(hMenu, -1, MF_BYPOSITION | MF_STRING, IDM_SIGN_OUT, L"Sign Out");
            }

            InsertMenuW(hMenu, -1, MF_BYPOSITION | MF_SEPARATOR, 0, NULL);
            InsertMenuW(hMenu, -1, MF_BYPOSITION | MF_STRING, IDM_EXIT, L"Exit");

            SetForegroundWindow(hwnd);
            TrackPopupMenu(hMenu, TPM_BOTTOMALIGN | TPM_LEFTALIGN, pt.x, pt.y, 0, hwnd, NULL);
            DestroyMenu(hMenu);
        }
        return 0;
    }

    case WM_COMMAND: {
        UINT cmd = LOWORD(wParam);
        if (cmd == IDM_OPEN_FILE) {
            FileImport::OpenFileDialog(hwndFloating, g_importCallbacks);
        }
        else if (cmd == IDM_CAPTURE) {
            UpdateReaderTitle(L"Select screen region...");
            ScreenSnipAndUpload::StartScreenSnip(g_hInstance, hwndFloating, false);
        }
        else if (cmd == IDM_CAPTURE_HANDWRITING) {
            UpdateReaderTitle(L"Select handwriting region...");
            ScreenSnipAndUpload::StartScreenSnip(g_hInstance, hwndFloating, true);
        }
        else if (cmd == IDM_APPEND_SNIP) {
            bool nextState = !ScreenSnipAndUpload::g_appendNextSnip.load();
            ScreenSnipAndUpload::g_appendNextSnip.store(nextState);
            UpdateReaderTitle(nextState ? L"Append Next Snip enabled" : L"Append Next Snip disabled");
        }
        else if (cmd == IDM_SIGN_IN) {
            UpdateReaderTitle(L"Opening browser for OAuth PKCE sign-in...");
            AuthAndProfileSync::StartPkceLoginAsync(hwndFloating);
        }
        else if (cmd == IDM_SIGN_OUT) {
            AuthAndProfileSync::ClearStoredTokens();
            ScreenSnipAndUpload::g_backendConfig.bearerToken.clear();
            g_isSignedIn = false;
            UpdateReaderTitle(L"Signed out and cleared encrypted credentials");
        }
        else if (cmd == IDM_SYNC_PROFILE) {
            UpdateReaderTitle(L"Syncing reading profile (ETag/If-Match)...");
            AuthAndProfileSync::ReadingProfile current;
            {
                std::lock_guard<std::mutex> lock(AuthAndProfileSync::g_stateMutex);
                current = AuthAndProfileSync::g_currentProfile;
            }
            AuthAndProfileSync::PushProfileWithETagAsync(hwndFloating, current);
        }
        else if (cmd == IDM_EXIT) {
            PostQuitMessage(0);
        }
        return 0;
    }

    case WM_DESTROY:
        PostQuitMessage(0);
        return 0;
    }
    return DefWindowProcW(hwnd, uMsg, wParam, lParam);
}

// Application entry point
int WINAPI wWinMain(HINSTANCE hInstance, HINSTANCE /*hPrevInstance*/, PWSTR /*pCmdLine*/, int /*nCmdShow*/) {
    g_hInstance = hInstance;
    RoInitialize(RO_INIT_MULTITHREADED);

    WNDCLASSW wc = { 0 };
    wc.lpfnWndProc = WindowProc;
    wc.hInstance = hInstance;
    wc.hbrBackground = (HBRUSH)(COLOR_WINDOW + 1);
    wc.lpszClassName = L"DyslexiaReaderHiddenWin";
    RegisterClassW(&wc);

    HWND hwndMessage = CreateWindowExW(0, wc.lpszClassName, L"MessageWindow", 0, 0, 0, 0, 0, HWND_MESSAGE, NULL, hInstance, NULL);

    // Configure System Tray icon
    NOTIFYICONDATAW nid = { 0 };
    nid.cbSize = sizeof(NOTIFYICONDATAW);
    nid.hWnd = hwndMessage;
    nid.uID = ID_TRAY_ICON;
    nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP;
    nid.uCallbackMessage = WM_TRAYICON;
    nid.hIcon = LoadIcon(NULL, IDI_APPLICATION);
    wcscpy_s(nid.szTip, L"Dyslexia Reader");
    Shell_NotifyIconW(NIM_ADD, &nid);

    // Register global hotkeys
    RegisterHotKey(hwndMessage, HOTKEY_CAPTURE, MOD_CONTROL | MOD_SHIFT, VK_SPACE);
    RegisterHotKey(hwndMessage, HOTKEY_CLIPBOARD, MOD_CONTROL | MOD_SHIFT, 0x56);     // 'V'
    RegisterHotKey(hwndMessage, HOTKEY_HANDWRITING, MOD_CONTROL | MOD_SHIFT, 0x48);   // 'H'
    RegisterHotKey(hwndMessage, HOTKEY_APPEND_TOGGLE, MOD_CONTROL | MOD_SHIFT, 0x41); // 'A'

    // Create Floating and Focus reader windows
    hwndFloating = CreateWindowExW(WS_EX_TOPMOST, wc.lpszClassName, L"Floating Reader", WS_OVERLAPPEDWINDOW, 100, 100, 560, 380, NULL, NULL, hInstance, NULL);
    ShowWindow(hwndFloating, SW_SHOW);

    int screenWidth = GetSystemMetrics(SM_CXSCREEN);
    int screenHeight = GetSystemMetrics(SM_CYSCREEN);
    hwndFocus = CreateWindowExW(WS_EX_TOPMOST, wc.lpszClassName, L"Focus Reader", WS_POPUP, 0, 0, screenWidth, screenHeight, NULL, NULL, hInstance, NULL);

    InitializeSessionAndProfile();
    if (g_isSignedIn) {
        UpdateReaderTitle(L"Restored encrypted session");
    }

    // Main message loop
    MSG msg = { 0 };
    while (GetMessageW(&msg, NULL, 0, 0)) {
        if (msg.message == WM_KEYDOWN && msg.wParam == 'O' && (GetKeyState(VK_CONTROL) & 0x8000)) {
            FileImport::OpenFileDialog(hwndFloating, g_importCallbacks);
            continue;
        }
        TranslateMessage(&msg);
        DispatchMessageW(&msg);
    }

    Shell_NotifyIconW(NIM_DELETE, &nid);
    RoUninitialize();
    return 0;
}