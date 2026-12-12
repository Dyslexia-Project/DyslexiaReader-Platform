#pragma once
#include <windows.h>
#include <shobjidl.h>   // IFileOpenDialog
#include <shellapi.h>   // DragAcceptFiles, DragQueryFileW, DragFinish
#include <fstream>
#include <sstream>
#include <string>
#include <vector>
#include <algorithm>
#include <cwctype>
#include <functional>

namespace FileImport {

    struct ImportCallbacks {
        // Triggered on the UI thread when a .txt file is loaded locally (100% offline)
        std::function<void(const std::wstring& text, const std::wstring& filePath)> onTextLoadedOffline;
        // Triggered when .pdf, .docx, .png, .jpg, or .webp is selected/dropped for WinHTTP extraction
        std::function<void(const std::wstring& filePath)> onRemoteExtractRequested;
        // Status or validation feedback message
        std::function<void(const std::wstring& statusMessage)> onStatusMessage;
    };

    inline std::wstring GetLowerExtension(const std::wstring& path) {
        size_t dotPos = path.find_last_of(L'.');
        if (dotPos == std::wstring::npos) return L"";
        std::wstring ext = path.substr(dotPos);
        std::transform(ext.begin(), ext.end(), ext.begin(), ::towlower);
        return ext;
    }

    inline bool IsSupportedExtension(const std::wstring& ext) {
        return ext == L".txt" || ext == L".pdf" || ext == L".docx" ||
            ext == L".png" || ext == L".jpg" || ext == L".jpeg" || ext == L".webp";
    }

    // Reads UTF-8 text files (with or without BOM) into std::wstring completely offline
    inline bool ReadUtf8FileOffline(const std::wstring& filePath, std::wstring& outContent) {
        std::ifstream file(filePath, std::ios::binary);
        if (!file.is_open()) return false;

        std::ostringstream buffer;
        buffer << file.rdbuf();
        std::string utf8 = buffer.str();

        // Strip UTF-8 BOM (EF BB BF) if present
        if (utf8.size() >= 3 &&
            static_cast<unsigned char>(utf8[0]) == 0xEF &&
            static_cast<unsigned char>(utf8[1]) == 0xBB &&
            static_cast<unsigned char>(utf8[2]) == 0xBF) {
            utf8.erase(0, 3);
        }

        if (utf8.empty()) {
            outContent.clear();
            return true;
        }

        int wideLen = MultiByteToWideChar(CP_UTF8, 0, utf8.data(), static_cast<int>(utf8.size()), nullptr, 0);
        if (wideLen <= 0) return false;

        outContent.resize(wideLen);
        MultiByteToWideChar(CP_UTF8, 0, utf8.data(), static_cast<int>(utf8.size()), &outContent[0], wideLen);
        return true;
    }

    // Routes the imported file based on its extension
    inline void ProcessImportedFile(const std::wstring& filePath, const ImportCallbacks& cb) {
        std::wstring ext = GetLowerExtension(filePath);
        if (!IsSupportedExtension(ext)) {
            if (cb.onStatusMessage) {
                cb.onStatusMessage(L"Unsupported format. Use .txt, .pdf, .docx, .png, .jpg, or .webp.");
            }
            return;
        }

        if (ext == L".txt") {
            std::wstring content;
            if (ReadUtf8FileOffline(filePath, content)) {
                if (cb.onTextLoadedOffline) cb.onTextLoadedOffline(content, filePath);
                if (cb.onStatusMessage) cb.onStatusMessage(L"Loaded .txt locally (offline mode)");
            }
            else if (cb.onStatusMessage) {
                cb.onStatusMessage(L"Failed to read the selected .txt file.");
            }
        }
        else {
            // .pdf, .docx, .png, .jpg, .webp -> Route to WinHTTP POST /api/v1/documents/extract
            if (cb.onRemoteExtractRequested) {
                cb.onRemoteExtractRequested(filePath);
            }
        }
    }

    // Native modern Windows file picker (Ctrl+O)
    inline void OpenFileDialog(HWND hwndOwner, const ImportCallbacks& cb) {
        HRESULT hr = CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED | COINIT_DISABLE_OLE1DDE);
        bool comInitialized = SUCCEEDED(hr);

        IFileOpenDialog* pFileOpen = nullptr;
        hr = CoCreateInstance(CLSID_FileOpenDialog, nullptr, CLSCTX_ALL, IID_PPV_ARGS(&pFileOpen));

        if (SUCCEEDED(hr) && pFileOpen) {
            COMDLG_FILTERSPEC fileTypes[] = {
                { L"All Supported Files (*.txt;*.pdf;*.docx;*.png;*.jpg;*.webp)", L"*.txt;*.pdf;*.docx;*.png;*.jpg;*.jpeg;*.webp" },
                { L"Plain Text Offline (*.txt)", L"*.txt" },
                { L"Documents (*.pdf;*.docx)", L"*.pdf;*.docx" },
                { L"Images & Handwriting (*.png;*.jpg;*.webp)", L"*.png;*.jpg;*.jpeg;*.webp" }
            };
            pFileOpen->SetFileTypes(ARRAYSIZE(fileTypes), fileTypes);
            pFileOpen->SetFileTypeIndex(1);
            pFileOpen->SetTitle(L"Import Document or Image - DyslexiaReader");

            if (SUCCEEDED(pFileOpen->Show(hwndOwner))) {
                IShellItem* pItem = nullptr;
                if (SUCCEEDED(pFileOpen->GetResult(&pItem)) && pItem) {
                    PWSTR pszFilePath = nullptr;
                    if (SUCCEEDED(pItem->GetDisplayName(SIGDN_FILESYSPATH, &pszFilePath)) && pszFilePath) {
                        std::wstring selectedPath(pszFilePath);
                        CoTaskMemFree(pszFilePath);
                        ProcessImportedFile(selectedPath, cb);
                    }
                    pItem->Release();
                }
            }
            pFileOpen->Release();
        }

        if (comInitialized) {
            CoUninitialize();
        }
    }

    // Drag-and-drop handler (WM_DROPFILES)
    inline void HandleDropFiles(HDROP hDrop, const ImportCallbacks& cb) {
        UINT fileCount = DragQueryFileW(hDrop, 0xFFFFFFFF, nullptr, 0);
        if (fileCount > 0) {
            UINT pathLen = DragQueryFileW(hDrop, 0, nullptr, 0);
            if (pathLen > 0) {
                std::wstring filePath(pathLen + 1, L'\0');
                DragQueryFileW(hDrop, 0, &filePath[0], pathLen + 1);
                filePath.resize(pathLen);
                ProcessImportedFile(filePath, cb);
            }
        }
        DragFinish(hDrop);
    }

} // namespace FileImport